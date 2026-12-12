from __future__ import annotations

import json
import re
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Literal

from openai import OpenAI
from pydantic import BaseModel

from src.core.llm.errors import InvalidStructuredOutputError, classify_provider_error

ProviderProfile = Literal["reasoning", "routing", "coding"]
TaskType = Literal[
    "analytical",
    "creative",
    "summarization",
    "classification",
    "structured_extraction",
    "coding",
    "fallback",
]


@dataclass
class LLMRequest:
    agent_name: str
    system_prompt: str
    user_prompt: str
    task_type: TaskType = "analytical"
    profile: ProviderProfile = "reasoning"
    temperature: float | None = None
    max_tokens: int | None = None
    timeout: int | None = None
    prompt_version: str | None = None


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
    prompt_version: str | None = None
    attempts: int = 1
    error_type: str | None = None
    structured_data: dict[str, Any] | None = None


def strip_json_fences(raw: str) -> str:
    cleaned = (raw or "").strip()
    match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return cleaned


class BaseLLMProvider(ABC):
    name: str

    @abstractmethod
    def generate(self, request: LLMRequest) -> LLMResponse: ...

    @abstractmethod
    def generate_structured(
        self,
        request: LLMRequest,
        schema: type[BaseModel],
    ) -> tuple[BaseModel, LLMResponse]: ...

    @abstractmethod
    def health_check(self) -> dict[str, Any]: ...


class OpenAICompatibleProvider(BaseLLMProvider):
    """Unified provider for OpenAI-compatible endpoints (NVIDIA NIM, Groq, OpenRouter)."""

    _client_lock = threading.Lock()
    _clients: dict[tuple[str, str], OpenAI] = {}

    def __init__(
        self,
        *,
        provider_name: str,
        model_id: str,
        base_url: str,
        api_key: str,
        default_max_tokens: int = 4096,
        default_timeout: int = 120,
    ) -> None:
        self.name = provider_name
        self.model_id = model_id
        self.base_url = base_url
        self.api_key = api_key
        self.default_max_tokens = default_max_tokens
        self.default_timeout = default_timeout

    @classmethod
    def _get_client(cls, base_url: str, api_key: str) -> OpenAI:
        key = (base_url, api_key)
        with cls._client_lock:
            client = cls._clients.get(key)
            if client is None:
                client = OpenAI(base_url=base_url, api_key=api_key)
                cls._clients[key] = client
            return client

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

    def generate(self, request: LLMRequest, *, json_mode: bool = False) -> LLMResponse:
        start = time.perf_counter()
        client = self._get_client(self.base_url, self.api_key)
        kwargs: dict[str, Any] = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": request.temperature if request.temperature is not None else 0.1,
            "max_tokens": request.max_tokens or self.default_max_tokens,
            "stream": False,
            "timeout": request.timeout or self.default_timeout,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            completion = client.chat.completions.create(**kwargs)
        except Exception as exc:
            err_lower = str(exc).lower()
            if json_mode and ("response_format" in err_lower or "json_object" in err_lower or "400" in err_lower):
                kwargs.pop("response_format", None)
                try:
                    completion = client.chat.completions.create(**kwargs)
                except Exception as retry_exc:
                    raise classify_provider_error(retry_exc, provider=self.name, model=self.model_id) from retry_exc
            else:
                raise classify_provider_error(exc, provider=self.name, model=self.model_id) from exc

        latency_ms = int((time.perf_counter() - start) * 1000)
        message = completion.choices[0].message
        content = self._extract_text_content(message.content)
        reasoning_content = self._extract_reasoning_content(message)
        usage = getattr(completion, "usage", None)

        return LLMResponse(
            content=content,
            provider=self.name,
            model=self.model_id,
            latency_ms=latency_ms,
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            total_tokens=getattr(usage, "total_tokens", None),
            reasoning_content=reasoning_content,
            prompt_version=request.prompt_version,
        )

    def generate_structured(
        self,
        request: LLMRequest,
        schema: type[BaseModel],
    ) -> tuple[BaseModel, LLMResponse]:
        resp = self.generate(request, json_mode=True)
        try:
            cleaned = strip_json_fences(resp.content)
            parsed = schema.model_validate_json(cleaned)
            content_fields = (
                "verified_observations",
                "key_findings",
                "strategic_conclusions",
                "immediate_actions",
                "competitive_intelligence",
                "short_form_hooks",
                "concept_proposals",
                "market_signals",
                "budget_recommendations",
                "portfolio_actions",
                "recommendations",
            )
            has_narrative = any(bool(getattr(parsed, fname, None)) for fname in content_fields)
            if not has_narrative:
                raise ValueError(
                    f"Structured response for {schema.__name__} contained no narrative observations or recommendations."
                )
            resp.structured_data = parsed.model_dump(mode="json")
            to_md = getattr(parsed, "to_markdown", None)
            if callable(to_md):
                resp.content = to_md()
            return parsed, resp
        except Exception as exc:
            raise InvalidStructuredOutputError(
                f"Structured output validation failed: {exc}",
                provider=self.name,
                model=self.model_id,
            ) from exc

    def health_check(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "model": self.model_id,
            "base_url": self.base_url,
            "configured": bool(self.api_key),
        }


class MockLLMProvider(BaseLLMProvider):
    """Deterministic Mock Provider adhering to the exact same BaseLLMProvider contract."""

    name = "mock"

    def __init__(
        self,
        *,
        fallback_builder: Callable[[], str] | None = None,
        structured_fallback_builder: Callable[[], BaseModel] | None = None,
    ) -> None:
        self.fallback_builder = fallback_builder
        self.structured_fallback_builder = structured_fallback_builder

    def generate(self, request: LLMRequest) -> LLMResponse:
        content = self.fallback_builder() if self.fallback_builder else ""
        return LLMResponse(
            content=content,
            provider="mock",
            model=f"mock-{request.profile}-rule-engine",
            latency_ms=0,
            used_mock=True,
            prompt_version=request.prompt_version,
        )

    def generate_structured(
        self,
        request: LLMRequest,
        schema: type[BaseModel],
    ) -> tuple[BaseModel, LLMResponse]:
        if self.structured_fallback_builder is not None:
            model_obj = self.structured_fallback_builder()
        else:
            raw = self.fallback_builder() if self.fallback_builder else "{}"
            model_obj = schema.model_validate(json.loads(strip_json_fences(raw)))

        to_md = getattr(model_obj, "to_markdown", None)
        rendered = to_md() if callable(to_md) else model_obj.model_dump_json()
        resp = LLMResponse(
            content=rendered,
            provider="mock",
            model=f"mock-{request.profile}-structured-engine",
            latency_ms=0,
            used_mock=True,
            prompt_version=request.prompt_version,
            structured_data=model_obj.model_dump(mode="json"),
        )
        return model_obj, resp

    def health_check(self) -> dict[str, Any]:
        return {"provider": "mock", "model": "mock-rule-engine", "configured": True}
