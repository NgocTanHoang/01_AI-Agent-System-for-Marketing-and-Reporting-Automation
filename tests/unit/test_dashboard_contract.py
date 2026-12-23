from src.init_db import init_db
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def test_dashboard_data_matches_contract_for_chart_artifact(tmp_path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    init_db(str(db_path))
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")

    service = CorePipelineService(
        repository=DatabaseTool(db_path=db_path, processed_dir=processed_dir),
        knowledge_db=BrandKnowledgeDB(
            db_path=str(tmp_path / "chromadb"),
            content_dir=str(tmp_path / "empty_content"),
            embedding_fn=SimpleHashEmbeddingFunction(),
        ),
        memory_db_path=tmp_path / "memory.db",
    )
    service.run_pipeline_sync(
        run_id="dash001",
        user_query="Váº½ biá»ƒu Ä‘á»“ doanh thu theo campaign vÃ  táº¡o dashboard KPI marketing ngáº¯n gá»n.",
    )
    dashboard = service.get_dashboard_data("dash001")

    assert set(dashboard.keys()) == {
        "kpi_cards",
        "charts",
        "agent_status",
        "insights",
        "recommendations",
        "last_run",
        "route_trace",
        "response_markdown",
        "report_markdown",
        "artifact",
        "agent_logs",
    }
    assert {
        "revenue_by_campaign",
        "product_sales_ranking",
        "campaign_roi",
        "sales_trend",
    }.issubset(set(dashboard["charts"].keys()))
    assert dashboard["last_run"]["run_id"] == "dash001"
    assert dashboard["last_run"]["status"] == "COMPLETED"
    assert dashboard["last_run"]["completed_at"] is not None
    assert dashboard["last_run"]["report_path"] is not None
    assert "route" in dashboard["route_trace"]
    assert dashboard["kpi_cards"]
    assert dashboard["response_markdown"]
    assert dashboard["report_markdown"]
    assert dashboard["artifact"] is not None
    for chart in dashboard["charts"].values():
        assert "labels" in chart
        assert "datasets" in chart

