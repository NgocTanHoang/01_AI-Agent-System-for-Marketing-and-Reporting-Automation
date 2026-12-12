from __future__ import annotations

import logging
import os
import random
import threading
import time
from typing import Any, Callable

from pydantic import BaseModel

from src.config import load_pipeline_settings
from src.core.llm.errors import InvalidStructuredOutputError, ProviderError
from src.core.llm.providers import (
    LLMRequest,
    LLMResponse,
    MockLLMProvider,
    OpenAICompatibleProvider,
    ProviderProfile,
    TaskType,
)
from src.core.llm.routing import ProviderTarget, resolve_task_chain

logger = logging.getLogger("core_llm")


class _RateLimiter:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.request_times: dict[str, list[float]] = {}

    def acquire(self, key: str, rpm: int) -> None:
        if rpm <= 0:
            return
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


class LLMGateway:
    """Centralized LLM Gateway handling provider abstraction, retries, rate limits, and structured outputs."""

    def __init__(
        self,
        *,
        max_retries_per_target: int = 2,
        backoff_base_seconds: float = 0.5,
        backoff_max_seconds: float = 4.0,
        rate_limiter: _RateLimiter | None = None,
    ) -> None:
        settings = load_pipeline_settings()
        llm_settings = settings["llm"]
        self.primary = llm_settings["primary"]
        self.backup = llm_settings["backup"]
        self.additional_fallbacks = llm_settings.get("fallbacks", [])
        self.mode_provider = os.getenv("MODEL_PROVIDER", "auto").lower()
        self.mock_mode = os.getenv("ENABLE_MOCK_LLM", "true").lower() in {"1", "true", "yes", "on"}
        self.routing_temperature = float(os.getenv("ROUTING_TEMPERATURE", "0.0"))
        self.coding_temperature = float(os.getenv("CODING_TEMPERATURE", "0.1"))
        self.reasoning_temperature = float(os.getenv("REASONING_TEMPERATURE", "0.1"))
        self.max_tokens = int(os.getenv("LLM_MAX_TOKENS", "4096"))
        ttft_env = os.getenv("LLM_TTFT_TIMEOUT_SECONDS")
        if ttft_env:
            self.timeout = int(max(10, min(float(ttft_env) * 2.0, float(os.getenv("LLM_TIMEOUT_SECONDS", "30")))))
        else:
            self.timeout = int(os.getenv("LLM_TIMEOUT_SECONDS", "120"))
        self.max_retries_per_target = max_retries_per_target
        self.backoff_base_seconds = backoff_base_seconds
        self.backoff_max_seconds = backoff_max_seconds
        self.rate_limiter = rate_limiter or _RateLimiter()

    def _temperature_for_profile(self, profile: ProviderProfile) -> float:
        if profile == "routing":
            return self.routing_temperature
        if profile == "coding":
            return self.coding_temperature
        return self.reasoning_temperature

    def _sleep_backoff(self, attempt: int) -> None:
        delay = min(self.backoff_base_seconds * (2**attempt) + random.uniform(0.0, 0.25), self.backoff_max_seconds)
        time.sleep(delay)

    def _build_provider(self, target: ProviderTarget) -> OpenAICompatibleProvider:
        return OpenAICompatibleProvider(
            provider_name=target.provider_name,
            model_id=target.model_id,
            base_url=target.base_url,
            api_key=target.api_key or "",
            default_max_tokens=self.max_tokens,
            default_timeout=self.timeout,
        )

    def complete(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        fallback_builder: Callable[[], str],
        profile: ProviderProfile = "reasoning",
        temperature: float | None = None,
        task_type: TaskType | None = None,
        prompt_version: str | None = None,
    ) -> LLMResponse:
        request = LLMRequest(
            agent_name=agent_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_type=task_type or "analytical",
            profile=profile,
            temperature=temperature if temperature is not None else self._temperature_for_profile(profile),
            max_tokens=self.max_tokens,
            timeout=self.timeout,
            prompt_version=prompt_version,
        )

        if self.mock_mode:
            logger.info("Mock mode active. Returning fallback content for agent: %s", agent_name)
            return MockLLMProvider(fallback_builder=fallback_builder).generate(request)

        targets = resolve_task_chain(agent_name, task_type=task_type)
        errors: list[str] = []
        last_error_type: str | None = None
        total_attempts = 0
        failed_auth_providers: set[str] = set()

        for target in targets:
            if target.provider_name in failed_auth_providers:
                continue
            if not target.api_key:
                errors.append(f"{target.provider_name}:{target.model_id}: missing API key ({target.key_env})")
                last_error_type = last_error_type or "authentication_error"
                continue

            provider = self._build_provider(target)
            retries = 0 if len(targets) >= 3 else self.max_retries_per_target
            for attempt in range(retries + 1):
                total_attempts += 1
                try:
                    if target.rpm_limit:
                        self.rate_limiter.acquire(f"{target.provider_name}:{target.model_id}", target.rpm_limit)
                    resp = provider.generate(request)
                    resp.attempts = total_attempts
                    resp.prompt_version = resp.prompt_version or request.prompt_version
                    return resp
                except ProviderError as exc:
                    last_error_type = exc.error_type
                    err_msg = f"{target.provider_name}:{target.model_id} [{exc.error_type}]: {exc}"
                    logger.warning("LLM attempt %d failed for %s: %s", attempt + 1, agent_name, err_msg)
                    errors.append(err_msg)
                    if exc.error_type == "authentication_error":
                        failed_auth_providers.add(target.provider_name)
                    if not exc.is_retryable or attempt >= retries:
                        break
                    self._sleep_backoff(attempt)

        logger.error("All providers failed for agent %s. Using deterministic fallback.", agent_name)
        return LLMResponse(
            content=fallback_builder(),
            provider="fallback",
            model=f"deterministic-{profile}-fallback",
            latency_ms=0,
            used_mock=True,
            error=" | ".join(errors) if errors else "No provider succeeded.",
            error_type=last_error_type or "provider_error",
            attempts=max(total_attempts, 1),
            prompt_version=prompt_version,
        )

    def generate_structured(
        self,
        *,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel],
        structured_fallback_builder: Callable[[], BaseModel],
        profile: ProviderProfile = "reasoning",
        temperature: float | None = None,
        task_type: TaskType | None = None,
        prompt_version: str | None = None,
        max_repair_attempts: int = 2,
    ) -> tuple[BaseModel, LLMResponse]:
        request = LLMRequest(
            agent_name=agent_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            task_type=task_type or "structured_extraction",
            profile=profile,
            temperature=temperature if temperature is not None else self._temperature_for_profile(profile),
            max_tokens=self.max_tokens,
            timeout=self.timeout,
            prompt_version=prompt_version,
        )

        if self.mock_mode:
            return MockLLMProvider(structured_fallback_builder=structured_fallback_builder).generate_structured(
                request, schema
            )

        targets = resolve_task_chain(agent_name, task_type=task_type)
        errors: list[str] = []
        last_error_type: str | None = None
        total_attempts = 0
        failed_auth_providers: set[str] = set()

        for target in targets:
            if target.provider_name in failed_auth_providers:
                continue
            if not target.api_key:
                errors.append(f"{target.provider_name}:{target.model_id}: missing API key ({target.key_env})")
                last_error_type = last_error_type or "authentication_error"
                continue

            provider = self._build_provider(target)
            current_request = request
            for repair_idx in range(max_repair_attempts + 1):
                total_attempts += 1
                try:
                    if target.rpm_limit:
                        self.rate_limiter.acquire(f"{target.provider_name}:{target.model_id}", target.rpm_limit)
                    parsed, resp = provider.generate_structured(current_request, schema)
                    resp.attempts = total_attempts
                    resp.prompt_version = resp.prompt_version or request.prompt_version
                    return parsed, resp
                except InvalidStructuredOutputError as exc:
                    last_error_type = exc.error_type
                    errors.append(f"{target.provider_name}:{target.model_id} [repair {repair_idx}]: {exc}")
                    if repair_idx >= max_repair_attempts:
                        break
                    current_request = LLMRequest(
                        agent_name=request.agent_name,
                        system_prompt=request.system_prompt,
                        user_prompt=(
                            f"{request.user_prompt}\n\n"
                            f"PREVIOUS OUTPUT FAILED VALIDATION:\n{exc}\n"
                            f"Return ONLY valid JSON matching schema {schema.__name__}."
                        ),
                        task_type=request.task_type,
                        profile="coding",
                        temperature=0.0,
                        max_tokens=request.max_tokens,
                        timeout=request.timeout,
                        prompt_version=request.prompt_version,
                    )
                except ProviderError as exc:
                    last_error_type = exc.error_type
                    errors.append(f"{target.provider_name}:{target.model_id} [{exc.error_type}]: {exc}")
                    if exc.error_type == "authentication_error":
                        failed_auth_providers.add(target.provider_name)
                    if not exc.is_retryable or len(targets) >= 3:
                        break
                    self._sleep_backoff(repair_idx)

        fallback_obj = structured_fallback_builder()
        to_md = getattr(fallback_obj, "to_markdown", None)
        content = to_md() if callable(to_md) else fallback_obj.model_dump_json()
        return fallback_obj, LLMResponse(
            content=content,
            provider="fallback",
            model=f"deterministic-{profile}-structured-fallback",
            latency_ms=0,
            used_mock=True,
            error=" | ".join(errors) if errors else "No provider succeeded.",
            error_type=last_error_type or "invalid_structured_output",
            attempts=max(total_attempts, 1),
            prompt_version=prompt_version,
            structured_data=fallback_obj.model_dump(mode="json"),
        )


class ModelRouterTool(LLMGateway):
    """Backward-compatible adapter preserving existing ModelRouterTool callers."""
