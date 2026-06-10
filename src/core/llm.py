from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Callable, Literal

from openai import OpenAI

from src.config import load_pipeline_settings


ProviderProfile = Literal["reasoning", "routing", "coding"]


@dataclass
class LLMResponse:
    content: str
    provider: str
    model: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    used_mock: bool = False
    error: str | None = None
    reasoning_content: str | None = None


@dataclass(frozen=True)
class ProviderTarget:
    provider_name: str
    model_id: str
    api_key: str | None
    base_url: str
    rpm_limit: int | None = None


class _RateLimiter:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.request_times: dict[str, list[float]] = {}

    def acquire(self, key: str, rpm: int) -> None:
        with self.lock:
            now = time.time()
            window_start = now - 60
            request_times = [item for item in self.request_times.get(key, []) if item >= window_start]
            if len(request_times) >= rpm:
                sleep_for = 60 - (now - request_times[0]) + 0.05
                if sleep_for > 0:
                    time.sleep(sleep_for)
            request_times.append(time.time())
            self.request_times[key] = request_times


class ModelRouterTool:
    def __init__(self) -> None:
        settings = load_pipeline_settings()
        llm_settings = settings["llm"]
        self.primary = llm_settings["primary"]
        self.backup = llm_settings["backup"]
        self.additional_fallbacks = llm_settings.get("fallbacks", [])
        self.mode_provider = os.getenv("MODEL_PROVIDER", "auto").lower()
        self.mock_mode = os.getenv("ENABLE_MOCK_LLM", "true").lower() in {"1", "true", "yes", "on"}
        self.primary_rpm = int(os.getenv("NVIDIA_RPM_LIMIT", "40"))
        self.openrouter_rpm = int(os.getenv("OPENROUTER_RPM_LIMIT", "60"))
        self.openai_compatible_model_id = os.getenv("NVIDIA_OPENAI_MODEL_ID", "openai/gpt-oss-120b")
        self.routing_model_id = os.getenv("OPENROUTER_ROUTING_MODEL_ID", self.openai_compatible_model_id)
        self.coding_model_id = os.getenv("OPENROUTER_CODING_MODEL_ID", self.openai_compatible_model_id)
        self.reasoning_fallback_model_id = os.getenv("OPENROUTER_REASONING_MODEL_ID", self.openai_compatible_model_id)
        self.routing_temperature = float(os.getenv("ROUTING_TEMPERATURE", "0.0"))
        self.coding_temperature = float(os.getenv("CODING_TEMPERATURE", "0.1"))
        self.reasoning_temperature = float(os.getenv("REASONING_TEMPERATURE", "0.1"))
        self.max_tokens = int(os.getenv("LLM_MAX_TOKENS", "4096"))
        self.timeout = int(os.getenv("LLM_TIMEOUT_SECONDS", "120"))
        self.rate_limiter = _RateLimiter()

    def _provider_api_keys(self) -> dict[str, str | None]:
        return {
            "nvidia": os.getenv("NVIDIA_API_KEY") or os.getenv("NVIDIA_NIM_API_KEY"),
            "openrouter": os.getenv("OPENROUTER_API_KEY"),
        }

    def _build_openrouter_chain(self, profile: ProviderProfile = "reasoning") -> list[ProviderTarget]:
        api_key = self._provider_api_keys()["openrouter"]
        if profile == "routing":
            preferred_model_ids = [
                self.routing_model_id,
                self.backup["model_id"].replace("openrouter/", ""),
                self.coding_model_id,
                self.reasoning_fallback_model_id,
            ]
        elif profile == "coding":
            preferred_model_ids = [
                self.coding_model_id,
                self.backup["model_id"].replace("openrouter/", ""),
                self.reasoning_fallback_model_id,
                self.routing_model_id,
            ]
        else:
            preferred_model_ids = [
                os.getenv("OPENROUTER_MODEL_ID", self.openai_compatible_model_id),
                self.reasoning_fallback_model_id,
                self.routing_model_id,
                self.coding_model_id,
            ]

        seen: set[str] = set()
        chain: list[ProviderTarget] = []
        model_ids = preferred_model_ids + [
            item["model_id"].replace("openrouter/", "")
            for item in self.additional_fallbacks
            if item.get("model_id")
        ]
        for model_id in model_ids:
            if model_id in seen:
                continue
            seen.add(model_id)
            chain.append(
                ProviderTarget(
                    provider_name="openrouter",
                    model_id=model_id,
                    api_key=api_key,
                    base_url="https://openrouter.ai/api/v1",
                    rpm_limit=self.openrouter_rpm,
                )
            )
        return chain

    def _providers(self, profile: ProviderProfile = "reasoning") -> list[ProviderTarget]:
        api_keys = self._provider_api_keys()
        nvidia_target = ProviderTarget(
            provider_name="nvidia-openai-compatible",
            model_id=self.openai_compatible_model_id,
            api_key=api_keys["nvidia"],
            base_url="https://integrate.api.nvidia.com/v1",
            rpm_limit=self.primary_rpm,
        )
        openrouter_chain = self._build_openrouter_chain(profile=profile)

        if self.mode_provider in {"openai-compatible", "nvidia", "nvidia-openai-compatible"}:
            return [nvidia_target] + openrouter_chain
        if self.mode_provider == "openrouter":
            return openrouter_chain + [nvidia_target]
        if profile in {"routing", "coding"}:
            return [nvidia_target] + openrouter_chain
        return [nvidia_target] + openrouter_chain

    def _temperature_for_profile(self, profile: ProviderProfile) -> float:
        if profile == "routing":
            return self.routing_temperature
        if profile == "coding":
            return self.coding_temperature
        return self.reasoning_temperature

    @staticmethod
    def _extract_text_content(message_content: object) -> str:
        if isinstance(message_content, str):
            return message_content
        if isinstance(message_content, list):
            parts: list[str] = []
            for item in message_content:
                if isinstance(item, dict):
                    text_value = item.get("text") or item.get("content")
                    if isinstance(text_value, str):
                        parts.append(text_value)
            return "\n".join(parts).strip()
        return ""

    @staticmethod
    def _extract_reasoning_content(message: object) -> str | None:
        reasoning = getattr(message, "reasoning_content", None)
        if isinstance(reasoning, str) and reasoning.strip():
            return reasoning.strip()

        nested_reasoning = getattr(message, "reasoning", None)
        if isinstance(nested_reasoning, str) and nested_reasoning.strip():
            return nested_reasoning.strip()
        if isinstance(nested_reasoning, dict):
            summary = nested_reasoning.get("summary")
            if isinstance(summary, str) and summary.strip():
                return summary.strip()
            content = nested_reasoning.get("content")
            if isinstance(content, str) and content.strip():
                return content.strip()
        return None

    def complete(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        fallback_builder: Callable[[], str],
        profile: ProviderProfile = "reasoning",
    ) -> LLMResponse:
        if self.mock_mode:
            return LLMResponse(
                content=fallback_builder(),
                provider="mock",
                model=f"mock-{profile}-rule-engine",
                latency_ms=0,
                used_mock=True,
            )

        errors: list[str] = []
        for target in self._providers(profile=profile):
            if not target.api_key:
                errors.append(f"{target.provider_name}:{target.model_id}: missing API key")
                continue

            start = time.perf_counter()
            try:
                if target.rpm_limit:
                    self.rate_limiter.acquire(f"{target.provider_name}:{target.model_id}", target.rpm_limit)

                client = OpenAI(base_url=target.base_url, api_key=target.api_key)
                completion = client.chat.completions.create(
                    model=target.model_id,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=self._temperature_for_profile(profile),
                    max_tokens=self.max_tokens,
                    stream=False,
                    timeout=self.timeout,
                )
                latency_ms = int((time.perf_counter() - start) * 1000)
                message = completion.choices[0].message
                content = self._extract_text_content(message.content)
                reasoning_content = self._extract_reasoning_content(message)
                usage = getattr(completion, "usage", None)

                return LLMResponse(
                    content=content,
                    provider=target.provider_name,
                    model=target.model_id,
                    latency_ms=latency_ms,
                    prompt_tokens=getattr(usage, "prompt_tokens", None),
                    completion_tokens=getattr(usage, "completion_tokens", None),
                    total_tokens=getattr(usage, "total_tokens", None),
                    reasoning_content=reasoning_content,
                )
            except Exception as exc:  # pragma: no cover
                errors.append(f"{target.provider_name}:{target.model_id}: {exc}")

        return LLMResponse(
            content=fallback_builder(),
            provider="fallback",
            model=f"deterministic-{profile}-fallback",
            latency_ms=0,
            used_mock=True,
            error=" | ".join(errors) if errors else "No provider succeeded.",
        )
