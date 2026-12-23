from __future__ import annotations

import pytest

from src.core.agents import MarketingAgents
from src.core.llm import LLMResponse, ModelRouterTool
from src.core.metrics import MetricsTool
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.core.router_agent import MarketingRouterAgent
from src.init_db import init_db
from src.tools import EnterpriseDataTools
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _build_env(tmp_path, monkeypatch, with_brand_docs: bool = True):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir(exist_ok=True)
    chroma_dir = tmp_path / "chromadb"
    content_dir = tmp_path / "marketing_content"
    content_dir.mkdir(exist_ok=True)
    if with_brand_docs:
        (content_dir / "tiktok_brand_guide.txt").write_text(
            "Di Dong Viet TikTok Brand Guideline: tone-of-voice creator, focus on trade-in, AI camera, and clear CTA.",
            encoding="utf-8",
        )
    init_db(str(db_path))
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")

    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    kb = BrandKnowledgeDB(
        db_path=str(chroma_dir),
        content_dir=str(content_dir),
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    if with_brand_docs:
        kb.ensure_brand_knowledge_fresh()
    service = CorePipelineService(
        repository=repo,
        knowledge_db=kb,
        memory_db_path=tmp_path / "memory.db",
    )
    return service, repo, kb


def test_all_agents_run_in_mock_mode(tmp_path, monkeypatch):
    service, repo, _ = _build_env(tmp_path, monkeypatch)
    snapshot = repo.load_snapshot()
    metrics = MetricsTool().compute(snapshot)
    agents = MarketingAgents(ModelRouterTool())

    r1 = agents.run_data_analyst(metrics, "Evidence tu SQL:\n| revenue | 1000 |")
    r2 = agents.run_market_research("smartphone 2026", [], "")
    r3 = agents.run_campaign_performance(metrics, "")
    r4 = agents.run_product_strategy(metrics, "")
    r5 = agents.run_creative_researcher("TikTok", [], "Evidence tu Vector DB:\nGuideline")
    r6 = agents.run_insight_synthesizer(metrics, r1.content, r2.content, r3.content, r4.content, r5.content)

    for resp in (r1, r2, r3, r4, r5, r6):
        assert isinstance(resp, LLMResponse)
        assert resp.content.strip()
        assert resp.used_mock is True
        assert resp.latency_ms >= 0


def test_fast_track_pipeline_executes_data_analyst_and_skips_others(tmp_path, monkeypatch):
    service, _, _ = _build_env(tmp_path, monkeypatch, with_brand_docs=False)
    res = service.run_pipeline_sync(run_id="ft001", user_query="list top revenue")

    assert res["status"] == "COMPLETED"
    assert "VND" in res["response_markdown"]
    statuses = {a.name: a.status for a in service.get_status().agent_status}
    assert statuses["Data Analyst Agent"] == "completed"
    for skipped in [
        "Market Research Agent",
        "Campaign Performance Agent",
        "Product Strategy Agent",
        "Creative Researcher Agent",
        "Insight Synthesizer Agent",
    ]:
        assert statuses[skipped] == "skipped"


def test_full_pipeline_isolates_single_agent_failure(tmp_path, monkeypatch):
    service, _, _ = _build_env(tmp_path, monkeypatch)

    def boom(*args, **kwargs):
        raise RuntimeError("Simulated Market Research Agent crash")

    monkeypatch.setattr(service.agents, "run_market_research", boom)
    res = service.run_pipeline_sync(
        run_id="fulliso01",
        user_query="Analyze comprehensive marketing strategy, SWOT, and TikTok campaign brief",
    )

    assert res["status"] == "COMPLETED"
    assert res["report_markdown"].startswith("# AI Marketing Intelligence Report")
    statuses = {a.name: a for a in service.get_status().agent_status}
    assert statuses["Market Research Agent"].status == "failed"
    assert "Simulated Market Research Agent crash" in (statuses["Market Research Agent"].error or "")
    assert statuses["Insight Synthesizer Agent"].status == "completed"


@pytest.mark.parametrize(
    "query,expected_route",
    [
        ("Doanh thu tháng gần nhất và top sản phẩm bán chạy là gì?", "sql"),
        ("Tra cứu brand guideline và tone of voice nội bộ", "vector"),
        ("Kết hợp số liệu ROI chiến dịch với brand guideline để viết kịch bản TikTok", "hybrid"),
    ],
)
def test_router_agent_routes_sql_vector_and_hybrid(tmp_path, monkeypatch, query, expected_route):
    _, repo, kb = _build_env(tmp_path, monkeypatch, with_brand_docs=True)
    router = MarketingRouterAgent(
        model_router=ModelRouterTool(),
        knowledge_db=kb,
        data_tools=EnterpriseDataTools(db_path=str(repo.db_path)),
    )
    evidence = router.gather_evidence(query)
    assert evidence.route == expected_route
    if expected_route in {"sql", "hybrid"}:
        assert evidence.sql_query
        assert evidence.sql_evidence
    if expected_route in {"vector", "hybrid"}:
        assert evidence.vector_evidence


def test_query_relaxation_retries_up_to_three_times(tmp_path, monkeypatch):
    service, _, _ = _build_env(tmp_path, monkeypatch, with_brand_docs=False)
    calls = []

    def always_empty(q):
        calls.append(q)
        from src.core.router_agent import RouteEvidence
        return RouteEvidence(route="sql", user_query=q, sql_query="SELECT 1", sql_evidence="", vector_evidence="")

    monkeypatch.setattr(service.router_agent, "gather_evidence", always_empty)
    ev = service._gather_evidence_with_retry("very specific query", "relax01", max_retries=3)
    assert len(calls) == 4  # 1 initial + 3 retries
    assert ev.sql_evidence == ""


def test_live_mode_missing_keys_falls_back_cleanly(monkeypatch):
    monkeypatch.setenv("ENABLE_MOCK_LLM", "false")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_NIM_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    router = ModelRouterTool()
    resp = router.complete(
        agent_name="Data Analyst Agent",
        system_prompt="sys",
        user_prompt="usr",
        fallback_builder=lambda: "deterministic-fallback-text",
    )
    assert resp.provider == "fallback"
    assert resp.content == "deterministic-fallback-text"
    assert resp.used_mock is True
    assert "missing API key" in (resp.error or "")
