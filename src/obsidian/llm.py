from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Callable, Literal

from litellm import completion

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


@dataclass(frozen=True)
class ProviderTarget:
    provider_name: str
    model_id: str
    api_key: str | None
    rpm_limit: int | None = None


class _RateLimiter:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.request_times: dict[str, list[float]] = {}

    def acquire(self, key: str, rpm: int) -> None:
        with self.lock:
            now = time.time()
            window_start = now - 60
            request_times = self.request_times.get(key, [])
            request_times = [item for item in request_times if item >= window_start]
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
        self.routing_model_id = os.getenv(
            "OPENROUTER_ROUTING_MODEL_ID",
            "openrouter/google/gemma-4-31b-it:free",
        )
        self.coding_model_id = os.getenv(
            "OPENROUTER_CODING_MODEL_ID",
            "openrouter/google/gemma-4-31b-it:free",
        )
        self.reasoning_fallback_model_id = os.getenv(
            "OPENROUTER_REASONING_MODEL_ID",
            "openrouter/openai/gpt-oss-120b:free",
        )
        self.routing_temperature = float(os.getenv("ROUTING_TEMPERATURE", "0.0"))
        self.coding_temperature = float(os.getenv("CODING_TEMPERATURE", "0.1"))
        self.reasoning_temperature = float(os.getenv("REASONING_TEMPERATURE", "0.2"))
        self.rate_limiter = _RateLimiter()

    def _provider_api_keys(self) -> dict[str, str | None]:
        return {
            "nvidia": os.getenv("NVIDIA_NIM_API_KEY") or os.getenv("NVIDIA_API_KEY"),
            "openrouter": os.getenv("OPENROUTER_API_KEY"),
        }

    def _build_openrouter_chain(self, profile: ProviderProfile = "reasoning") -> list[ProviderTarget]:
        api_key = self._provider_api_keys()["openrouter"]
        seen: set[str] = set()
        chain: list[ProviderTarget] = []
        if profile == "routing":
            preferred_model_ids = [
                self.routing_model_id,
                self.backup["model_id"],
                self.coding_model_id,
                self.reasoning_fallback_model_id,
            ]
        elif profile == "coding":
            preferred_model_ids = [
                self.coding_model_id,
                self.backup["model_id"],
                self.reasoning_fallback_model_id,
                self.routing_model_id,
            ]
        else:
            preferred_model_ids = [
                self.backup["model_id"],
                self.reasoning_fallback_model_id,
                self.routing_model_id,
                self.coding_model_id,
            ]
        model_ids = preferred_model_ids + [
            item["model_id"] for item in self.additional_fallbacks if item.get("model_id")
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
                    rpm_limit=self.openrouter_rpm,
                )
            )
        return chain

    def _providers(self, profile: ProviderProfile = "reasoning") -> list[ProviderTarget]:
        api_keys = self._provider_api_keys()
        nvidia_target = ProviderTarget(
            provider_name="nvidia",
            model_id=self.primary["model_id"],
            api_key=api_keys["nvidia"],
            rpm_limit=self.primary_rpm,
        )
        openrouter_chain = self._build_openrouter_chain(profile=profile)

        if profile in {"routing", "coding"}:
            preferred = openrouter_chain + [nvidia_target]
        elif self.mode_provider == "openrouter":
            preferred = openrouter_chain + [nvidia_target]
        elif self.mode_provider == "nvidia":
            preferred = [nvidia_target] + openrouter_chain
        else:
            preferred = [nvidia_target] + openrouter_chain

        return preferred

    def _temperature_for_profile(self, profile: ProviderProfile) -> float:
        if profile == "routing":
            return self.routing_temperature
        if profile == "coding":
            return self.coding_temperature
        return self.reasoning_temperature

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
                    rate_key = f"{target.provider_name}:{target.model_id}"
                    self.rate_limiter.acquire(rate_key, target.rpm_limit)
                response = completion(
                    model=target.model_id,
                    api_key=target.api_key,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    timeout=90,
                    temperature=self._temperature_for_profile(profile),
                    max_tokens=1800,
                )
                latency_ms = int((time.perf_counter() - start) * 1000)
                content = response["choices"][0]["message"]["content"]
                return LLMResponse(
                    content=content,
                    provider=target.provider_name,
                    model=target.model_id,
                    latency_ms=latency_ms,
                    prompt_tokens=(response.get("usage") or {}).get("prompt_tokens"),
                    completion_tokens=(response.get("usage") or {}).get("completion_tokens"),
                    total_tokens=(response.get("usage") or {}).get("total_tokens"),
                )
            except Exception as exc:  # pragma: no cover - exact provider failure varies
                errors.append(f"{target.provider_name}:{target.model_id}: {exc}")

        return LLMResponse(
            content=fallback_builder(),
            provider="fallback",
            model=f"deterministic-{profile}-fallback",
            latency_ms=0,
            used_mock=True,
            error=" | ".join(errors) if errors else "No provider succeeded.",
        )
