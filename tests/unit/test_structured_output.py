from __future__ import annotations

from unittest.mock import MagicMock

from src.core.llm import InvalidStructuredOutputError, LLMGateway, LLMResponse
from src.core.schemas_agents import AnalysisResult, FinalInsightReport


def test_structured_output_repairs_invalid_json_within_bounds(monkeypatch):
    monkeypatch.setenv("ENABLE_MOCK_LLM", "false")
    monkeypatch.setenv("NVIDIA_API_KEY", "nv-key")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    gw = LLMGateway(max_retries_per_target=1, backoff_base_seconds=0.0, backoff_max_seconds=0.0)
    valid_obj = AnalysisResult(
        verified_observations=["Revenue 2000 VND"],
        key_findings=["Revenue 2000 VND"],
        calculated_metrics={"ASP": 133.3},
        assumptions=["Excludes COGS"],
        missing_information=["CTR", "CPC", "AOV"],
        recommendations=["Scale top SKU"],
        confidence="medium",
    )
    fake_provider = MagicMock()
    fake_provider.generate_structured.side_effect = [
        InvalidStructuredOutputError("Bad JSON", provider="nvidia-nim", model="m"),
        (valid_obj, LLMResponse(content=valid_obj.to_markdown(), provider="nvidia-nim", model="m", latency_ms=15, structured_data=valid_obj.model_dump(mode="json"))),
    ]
    monkeypatch.setattr(gw, "_build_provider", lambda target: fake_provider)

    parsed, resp = gw.generate_structured(
        agent_name="Data Analyst Agent",
        system_prompt="sys",
        user_prompt="usr",
        schema=AnalysisResult,
        structured_fallback_builder=lambda: AnalysisResult(key_findings=["fallback"]),
        max_repair_attempts=2,
    )
    assert parsed.key_findings == ["Revenue 2000 VND"]
    assert resp.attempts == 2
    assert resp.structured_data["missing_information"] == ["CTR", "CPC", "AOV"]


def test_structured_output_falls_back_after_repair_exhaustion(monkeypatch):
    monkeypatch.setenv("ENABLE_MOCK_LLM", "false")
    monkeypatch.setenv("NVIDIA_API_KEY", "nv-key")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    gw = LLMGateway(max_retries_per_target=0, backoff_base_seconds=0.0, backoff_max_seconds=0.0)
    fake_provider = MagicMock()
    fake_provider.generate_structured.side_effect = InvalidStructuredOutputError("Malformed", provider="nvidia-nim", model="m")
    monkeypatch.setattr(gw, "_build_provider", lambda target: fake_provider)

    parsed, resp = gw.generate_structured(
        agent_name="Insight Synthesizer Agent",
        system_prompt="sys",
        user_prompt="usr",
        schema=FinalInsightReport,
        structured_fallback_builder=lambda: FinalInsightReport(
            strategic_conclusions=["Deterministic conclusion"],
            missing_information=["AOV", "COGS"],
        ),
        max_repair_attempts=1,
    )
    assert isinstance(parsed, FinalInsightReport)
    assert resp.provider == "fallback"
    assert resp.error_type == "invalid_structured_output"
    assert "Deterministic conclusion" in resp.content
    assert resp.structured_data["missing_information"] == ["AOV", "COGS"]
