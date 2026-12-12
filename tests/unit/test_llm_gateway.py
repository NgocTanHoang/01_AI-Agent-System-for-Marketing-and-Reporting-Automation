from __future__ import annotations

from unittest.mock import MagicMock

from src.core.llm import (
    AuthenticationError,
    InvalidRequestError,
    LLMGateway,
    LLMRequest,
    LLMResponse,
    MockLLMProvider,
    ProviderTarget,
    RateLimitError,
    TimeoutError,
    classify_provider_error,
    resolve_task_chain,
)
from src.core.schemas_agents import AnalysisResult


def test_error_classification_retryable_vs_non_retryable():
    auth_err = classify_provider_error(RuntimeError("401 Unauthorized invalid api key"), provider="nvidia", model="m1")
    bad_err = classify_provider_error(RuntimeError("400 BadRequest invalid model"), provider="nvidia", model="m1")
    rl_err = classify_provider_error(RuntimeError("429 RateLimit exceeded"), provider="groq", model="m2")
    to_err = classify_provider_error(RuntimeError("Request timed out"), provider="openrouter", model="m3")

    assert isinstance(auth_err, AuthenticationError)
    assert auth_err.is_retryable is False
    assert isinstance(bad_err, InvalidRequestError)
    assert bad_err.is_retryable is False
    assert isinstance(rl_err, RateLimitError)
    assert rl_err.is_retryable is True
    assert isinstance(to_err, TimeoutError)
    assert to_err.is_retryable is True


def test_gateway_retries_retryable_error_and_recovers(monkeypatch):
    monkeypatch.setenv("ENABLE_MOCK_LLM", "false")
    monkeypatch.setenv("NVIDIA_API_KEY", "nv-test-key")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)

    gw = LLMGateway(max_retries_per_target=2, backoff_base_seconds=0.0, backoff_max_seconds=0.0)
    fake_provider = MagicMock()
    fake_provider.generate.side_effect = [
        RateLimitError("429", provider="nvidia-nim", model="openai/gpt-oss-20b"),
        LLMResponse(content="Recovered OK", provider="nvidia-nim", model="openai/gpt-oss-20b", latency_ms=12, total_tokens=42),
    ]
    monkeypatch.setattr(gw, "_build_provider", lambda target: fake_provider)

    resp = gw.complete(
        agent_name="Data Analyst Agent",
        system_prompt="sys",
        user_prompt="usr",
        fallback_builder=lambda: "fallback",
        prompt_version="1.1.0",
    )
    assert resp.content == "Recovered OK"
    assert resp.attempts == 2
    assert resp.total_tokens == 42
    assert resp.prompt_version == "1.1.0"


def test_gateway_fails_fast_on_auth_error_and_falls_back(monkeypatch):
    monkeypatch.setenv("ENABLE_MOCK_LLM", "false")
    monkeypatch.setenv("NVIDIA_API_KEY", "nv-bad-key")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)

    gw = LLMGateway(max_retries_per_target=2, backoff_base_seconds=0.0, backoff_max_seconds=0.0)
    fake_provider = MagicMock()
    fake_provider.generate.side_effect = AuthenticationError("401 bad key", provider="nvidia-nim", model="m")
    monkeypatch.setattr(gw, "_build_provider", lambda target: fake_provider)

    resp = gw.complete(
        agent_name="Data Analyst Agent",
        system_prompt="sys",
        user_prompt="usr",
        fallback_builder=lambda: "safe-fallback",
    )
    assert fake_provider.generate.call_count == 1  # fail-fast, no retry on auth error
    assert resp.provider == "fallback"
    assert resp.content == "safe-fallback"
    assert resp.error_type == "authentication_error"


def test_task_routing_includes_openrouter_fallback(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    chain = resolve_task_chain("Creative Researcher Agent", task_type="creative")
    providers = [t.provider_name for t in chain]
    assert "groq" in providers
    assert "openrouter" in providers
    assert isinstance(chain[0], ProviderTarget)


def test_mock_provider_implements_generate_and_structured():
    provider = MockLLMProvider(
        fallback_builder=lambda: "mock text",
        structured_fallback_builder=lambda: AnalysisResult(key_findings=["k1"], verified_observations=["v1"]),
    )
    req = LLMRequest(agent_name="Data Analyst Agent", system_prompt="s", user_prompt="u")
    text_resp = provider.generate(req)
    parsed, struct_resp = provider.generate_structured(req, AnalysisResult)

    assert text_resp.content == "mock text"
    assert text_resp.used_mock is True
    assert isinstance(parsed, AnalysisResult)
    assert struct_resp.structured_data["key_findings"] == ["k1"]
    assert provider.health_check()["configured"] is True
