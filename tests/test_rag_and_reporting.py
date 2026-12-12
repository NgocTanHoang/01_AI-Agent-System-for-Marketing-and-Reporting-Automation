from __future__ import annotations

import json
from datetime import datetime

from src.core.fallbacks import get_recommendations_fallback
from src.core.metrics import MetricsTool
from src.core.reporting import ReportExportTool
from src.core.schemas import AgentStatus
from src.core.utils.dashboard_builder import build_chart_artifact, build_dashboard, build_document_artifact
from src.init_db import init_db
from src.core.repository import DatabaseTool
from src.core.llm import ModelRouterTool
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def test_rag_chromadb_ingestion_chunking_search_and_empty_handling(tmp_path):
    chroma_dir = tmp_path / "chromadb"
    content_dir = tmp_path / "marketing_content"
    content_dir.mkdir()

    (content_dir / "tiktok_findx.txt").write_text(
        "Di Dong Viet TikTok Playbook for Find X.\n\n"
        + ("Creator tone-of-voice should highlight AI camera and fast trade-in offers. " * 12),
        encoding="utf-8",
    )

    kb = BrandKnowledgeDB(
        db_path=str(chroma_dir),
        content_dir=str(content_dir),
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    assert kb.ensure_brand_knowledge_fresh() is True
    assert kb.count() >= 2

    chunks = kb._chunk_text("A" * 600, chunk_size=500, overlap=50)
    assert len(chunks) == 2

    found = kb.search("TikTok Find X creator AI camera", n_results=3, score_threshold=0.05)
    assert "tiktok_findx.txt" in found
    assert "Relevance" in found

    filtered = kb.search(
        "TikTok Find X",
        n_results=3,
        score_threshold=0.05,
        where={"channel": "TikTok", "product_line": "Find X"},
    )
    assert "tiktok_findx.txt" in filtered

    empty_filtered = kb.search(
        "TikTok Find X",
        n_results=3,
        score_threshold=0.05,
        where={"channel": "YouTube"},
    )
    assert "Không tìm thấy" in empty_filtered


def test_report_exporter_contract_and_dashboard_artifacts(tmp_path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")
    metrics = MetricsTool().compute(repo.load_snapshot())
    recommendations = get_recommendations_fallback(metrics)

    exporter = ReportExportTool()
    report_md = exporter.sanitize_report_markdown(
        exporter.build_report(
            run_id="rep001",
            metrics=metrics,
            agent_outputs={"Market Research Agent": "- AI camera trend", "Creative Researcher Agent": "- Hook 1"},
            search_results=[],
            recommendations=recommendations,
        )
    )
    assert exporter.report_meets_contract(report_md) is True
    assert "## 1. Tóm tắt điều hành" in report_md
    assert "### SWOT" in report_md
    assert "CTR, CPC, AOV" in report_md
    assert "chưa khả dụng" in report_md

    statuses = [AgentStatus(name="Data Analyst Agent", status="completed", summary="OK")]
    dashboard = build_dashboard(
        run_id="rep001",
        metrics=metrics,
        agent_status=statuses,
        insights=["Insight 1"],
        recommendations=recommendations,
        pipeline_status="COMPLETED",
        started_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
        report_path="report_rep001.md",
        route_trace={"route": "sql"},
    )
    serialized = json.loads(dashboard.model_dump_json())
    assert len(serialized["kpi_cards"]) == 8
    assert serialized["kpi_cards"][6]["status"] == "missing"

    chart_art = build_chart_artifact(
        run_id="rep001",
        metrics=metrics,
        recommendations=recommendations,
        insights=["Insight 1"],
        agent_status=statuses,
        pipeline_status="COMPLETED",
        started_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
        report_path=None,
        route_trace={"route": "sql"},
    )
    assert chart_art.type == "chart"
    assert len(chart_art.charts) == 4

    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    doc_art = build_document_artifact(
        run_id="rep001",
        user_query="Write brief",
        route_trace={"route": "hybrid", "sql_evidence": "ok", "vector_evidence": "ok"},
        outputs={"Insight Synthesizer Agent": "- Key synthesis"},
        model_router=ModelRouterTool(),
        set_agent_status_fn=lambda *a, **k: None,
        log_agent_fn=lambda *a, **k: None,
        log_reasoning_fn=lambda *a, **k: None,
    )
    assert doc_art.type == "document"
    assert "EXECUTIVE MARKETING BRIEF" in (doc_art.markdown or "")
