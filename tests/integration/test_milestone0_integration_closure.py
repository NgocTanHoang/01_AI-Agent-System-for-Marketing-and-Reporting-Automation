from __future__ import annotations

import asyncio
import json

import httpx

import app as app_module
from src.core.knowledge import DataAvailabilityStatus, MarketingDomainIntelligenceLayer
from src.core.metrics import MetricsTool
from src.core.pipeline import CorePipelineService
from src.core.prompts import PromptRegistry
from src.core.reporting import ReportExportTool
from src.core.repository import DatabaseTool
from src.core.router_agent import MarketingRouterAgent
from src.core.schemas import AgentStatus
from src.core.utils.dashboard_builder import build_dashboard, build_document_artifact
from src.core.utils.state_manager import redact_sensitive_text, sanitize_structured_payload
from src.init_db import init_db
from src.tools import EnterpriseDataTools
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _build_isolated_pipeline(tmp_path, monkeypatch, *, with_brand_docs: bool = True):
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


def test_m0_tool_registry_domain_layer_and_structured_persistence_fast_track(tmp_path, monkeypatch):
    service, _, _ = _build_isolated_pipeline(tmp_path, monkeypatch, with_brand_docs=False)
    res = service.run_pipeline_sync(run_id="m0fast01", user_query="list top revenue and check AOV and CTR")

    assert res["status"] == "COMPLETED"
    trace = service.state.route_trace
    tool_names = [item["tool_name"] for item in trace.get("tool_executions", [])]
    assert "compute_metrics" in tool_names
    assert "evaluate_formula" in tool_names
    assert "sql_query" in tool_names
    assert "export_report" in tool_names

    domain_ctx = trace.get("domain_context", {})
    assert domain_ctx.get("primary_domain") == "digital_social_marketing"
    assert MarketingDomainIntelligenceLayer.classify_query_domain("list top revenue") == "marketing_analytics_measurement"
    assert "metric.aov" in domain_ctx.get("unsupported_requested_metrics", [])
    assert "metric.ctr" in domain_ctx.get("unsupported_requested_metrics", [])
    # Anti-mechanical: simple lookup must omit strategic frameworks
    assert domain_ctx.get("applicable_frameworks") == []
    assert len(domain_ctx.get("omitted_frameworks", [])) >= 2

    data_agent_status = next(a for a in service.get_status().agent_status if a.name == "Data Analyst Agent")
    assert isinstance(data_agent_status.structured_data, dict)
    assert data_agent_status.prompt_version == "1.1.0"
    assert data_agent_status.attempts == 1
    assert "metric.aov" in data_agent_status.structured_data.get("missing_information", [])

    dashboard = service.get_dashboard_data("m0fast01")
    persisted_agent = next(a for a in dashboard["agent_status"] if a["name"] == "Data Analyst Agent")
    assert isinstance(persisted_agent["structured_data"], dict)
    assert persisted_agent["prompt_version"] == "1.1.0"


def test_m0_strategic_query_selects_frameworks_and_vector_tool(tmp_path, monkeypatch):
    service, _, _ = _build_isolated_pipeline(tmp_path, monkeypatch, with_brand_docs=True)
    res = service.run_pipeline_sync(
        run_id="m0full01",
        user_query="Analyze comprehensive marketing strategy, SWOT, STP, and TikTok campaign brief using brand guideline and ROI",
    )
    assert res["status"] == "COMPLETED"

    trace = service.state.route_trace
    tool_names = [item["tool_name"] for item in trace.get("tool_executions", [])]
    assert "vector_search" in tool_names
    assert "sql_query" in tool_names

    domain_ctx = trace.get("domain_context", {})
    assert "framework.swot" in domain_ctx.get("applicable_frameworks", [])
    assert "framework.stp" in domain_ctx.get("applicable_frameworks", [])
    assert "rule.budget_reallocation_caution" in domain_ctx.get("applicable_decision_rules", [])

    synthesizer = next(a for a in service.get_status().agent_status if a.name == "Insight Synthesizer Agent")
    assert isinstance(synthesizer.structured_data, dict)
    assert synthesizer.structured_data.get("applied_frameworks")
    assert res["artifact"] is not None and res["artifact"]["type"] == "document"

    composer = next(a for a in service.get_status().agent_status if a.name == "Artifact Composer Agent")
    assert composer.prompt_version == "1.0.0"


def test_m0_prompt_registry_in_router_relaxation_and_document_artifact(tmp_path, monkeypatch):
    service, repo, kb = _build_isolated_pipeline(tmp_path, monkeypatch, with_brand_docs=True)
    router = MarketingRouterAgent(
        knowledge_db=kb,
        data_tools=EnterpriseDataTools(db_path=str(repo.db_path)),
        prompt_registry=PromptRegistry(),
    )
    assert router.decide_route("Tra cứu brand guideline và tone of voice") == "vector"
    sql = router.generate_sql_query("Top sản phẩm bán chạy theo doanh thu")
    assert sql.strip().upper().startswith("SELECT")

    relaxed = service._relax_query("rất chi tiết về doanh thu iphone 16 pro max", 0, "sql")
    assert isinstance(relaxed, str) and len(relaxed) > 0

    artifact = build_document_artifact(
        run_id="doc001",
        user_query="Write marketing brief",
        route_trace={"route": "hybrid", "sql_evidence": "ok", "vector_evidence": "ok"},
        outputs={"Insight Synthesizer Agent": "- Key insight"},
        model_router=service.router,
        set_agent_status_fn=service._set_agent_status,
        log_agent_fn=service._log_agent,
        log_reasoning_fn=service._log_reasoning,
        prompt_registry=service.prompt_registry,
    )
    assert artifact.type == "document"
    assert "EXECUTIVE MARKETING BRIEF" in (artifact.markdown or "")


def test_m0_metric_consistency_and_legacy_agent_status_compat(tmp_path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")
    layer = MarketingDomainIntelligenceLayer()
    metrics = MetricsTool(knowledge_layer=layer).compute(repo.load_snapshot())

    # Single source of truth alignment with config/knowledge/metrics.yaml
    assert metrics["AOV"] is None
    assert metrics["ASP"] is not None
    assert metrics["metric_definitions"]["ASP"]["knowledge_id"] == "metric.asp"
    assert metrics["metric_definitions"]["AOV"]["status"] == DataAvailabilityStatus.UNSUPPORTED.value
    assert metrics["metric_definitions"]["attributed_revenue_to_budget_ratio"]["status"] == DataAvailabilityStatus.PARTIALLY_SUPPORTED.value
    assert "true_profit" in metrics["unavailable_metrics"]
    assert "actual_cpa" in metrics["unavailable_metrics"]

    dashboard = build_dashboard(
        run_id="m0dash",
        metrics=metrics,
        agent_status=[AgentStatus(name="Data Analyst Agent", status="completed", summary="OK")],
        insights=[],
        recommendations=[],
        pipeline_status="COMPLETED",
        started_at=None,
        completed_at=None,
        report_path=None,
        route_trace={"route": "sql"},
    )
    assert len(dashboard.kpi_cards) == 8
    assert dashboard.kpi_cards[2].label == "Doanh thu sau MKT (Chưa trừ COGS)"
    assert "ASP:" in dashboard.kpi_cards[1].description
    assert dashboard.charts["product_matrix"].meta["portfolio_asp"] == metrics["ASP"]
    assert dashboard.charts["channel_performance"].datasets[0]["label"] == "ROI (Proxy)"

    report = ReportExportTool().build_report(
        run_id="m0rep",
        metrics=metrics,
        agent_outputs={},
        search_results=[],
        recommendations=[],
        structured_outputs={"Data Analyst Agent": {"assumptions": ["Proxy excludes COGS"], "missing_information": ["CTR"]}},
    )
    assert "ROI (proxy)" in report
    assert "lợi nhuận proxy" in report
    assert "giá bán trung bình (ASP)" in report
    assert "Proxy excludes COGS" in report

    # Legacy AgentStatus JSON without new fields must still validate cleanly
    legacy_status = AgentStatus.model_validate({"name": "Data Analyst Agent", "status": "completed", "summary": "Legacy"})
    assert legacy_status.structured_data is None
    assert legacy_status.prompt_version is None

    # Secret redaction guardrails
    assert "[REDACTED]" in redact_sensitive_text("Using key nvapi-secretvalue123456789")
    cleaned = sanitize_structured_payload({"api_key": "nvapi-secret123456", "nested": ["Bearer abcdef123456"]})
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["nested"][0] == "[REDACTED]"


def test_m0_api_and_sse_backward_compatibility(tmp_path, monkeypatch):
    service, repo, _ = _build_isolated_pipeline(tmp_path, monkeypatch, with_brand_docs=False)
    monkeypatch.setattr(app_module, "DATABASE_PATH", repo.db_path)
    monkeypatch.setattr(app_module, "PROCESSED_DATA_DIR", repo.processed_dir)
    monkeypatch.setattr(app_module, "REPOSITORY", repo)
    monkeypatch.setattr(app_module, "PIPELINE", service)

    service.run_pipeline_sync(run_id="m0api01", user_query="list top revenue")

    async def _req(url: str):
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get(url)

    dash = asyncio.run(_req("/api/dashboard-data?run_id=m0api01"))
    sse = asyncio.run(_req("/api/stream/pipeline-status?run_id=m0api01"))
    assert dash.status_code == 200
    assert dash.json()["kpi_cards"][2]["label"] == "Doanh thu sau MKT (Chưa trừ COGS)"
    assert sse.status_code == 200
    first_event = json.loads(sse.text.strip().splitlines()[0][len("data: "):])
    assert first_event["run_id"] == "m0api01"
    assert first_event["status"] == "COMPLETED"
