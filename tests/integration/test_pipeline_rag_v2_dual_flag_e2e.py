from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as web_app
from src.config import DATA_DIR, load_pipeline_settings
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.rag.bootstrap import bootstrap_knowledge_v2
from src.rag.runtime_adapter import RetrievalGateway


def _make_isolated_pipeline(tmp_path: Path, *, rag_v2_enabled: bool, monkeypatch: pytest.MonkeyPatch) -> CorePipelineService:
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("MODEL_PROVIDER", "mock")
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")
    mem_db = tmp_path / "memory.db"

    if rag_v2_enabled:
        bootstrap_knowledge_v2(output_dir=tmp_path / "rag_v2", collection_name="marketing_knowledge_v2")
        # Idempotent second call
        second = bootstrap_knowledge_v2(output_dir=tmp_path / "rag_v2", collection_name="marketing_knowledge_v2")
        assert second["ingested"] == 0
        assert second["skipped"] == 9

        gw = RetrievalGateway(
            rag_v2_enabled=True,
            lifecycle_db_path=tmp_path / "rag_v2" / "knowledge_lifecycle.db",
            chroma_db_path=tmp_path / "rag_v2" / "chromadb",
            bm25_index_path=tmp_path / "rag_v2" / "chromadb" / "bm25_index_v2.json",
            collection_name="marketing_knowledge_v2",
        )
    else:
        gw = RetrievalGateway(
            rag_v2_enabled=False,
            lifecycle_db_path=tmp_path / "rag_v1_unused.db",
            chroma_db_path=tmp_path / "rag_v1_chromadb",
        )

    return CorePipelineService(
        repository=repo,
        memory_db_path=mem_db,
        retrieval_gateway=gw,
        rag_v2_enabled=rag_v2_enabled,
    )


def test_dual_flag_off_preserves_rag_v1_and_production_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    prod_lifecycle_db = DATA_DIR / "knowledge_lifecycle.db"
    existed_before = prod_lifecycle_db.exists()

    service = _make_isolated_pipeline(tmp_path, rag_v2_enabled=False, monkeypatch=monkeypatch)
    result = service.run_pipeline_sync(user_query="Analyze TikTok campaign ROI and sales performance")
    assert result["status"] == "COMPLETED"
    assert not (tmp_path / "rag_v1_unused.db").exists()
    assert service.state.citations == []
    assert service.state.retrieval_trace is None
    assert prod_lifecycle_db.exists() == existed_before

    settings = load_pipeline_settings()
    assert bool((settings.get("retrieval") or {}).get("rag_v2_enabled", False)) is False


def test_dual_flag_on_full_and_fast_track_e2e_with_citations_and_sse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    service = _make_isolated_pipeline(tmp_path, rag_v2_enabled=True, monkeypatch=monkeypatch)

    # 1. Full 6-agent parallel hybrid query
    res_full = service.run_pipeline_sync(
        user_query="Hãy phân tích hiệu suất các chiến dịch TikTok và chiến lược thương hiệu Di Động Việt 2026"
    )
    assert res_full["status"] == "COMPLETED"
    assert len(service.state.citations) >= 1
    assert service.state.retrieval_trace is not None
    assert service.state.retrieval_trace["engine"] == "rag_v2"
    assert "## Verified Evidence & Citations" in res_full["report_markdown"]
    assert service.report_exporter.report_meets_contract(res_full["report_markdown"])

    dashboard = service.get_dashboard_data()
    assert len(dashboard["citations"]) >= 1
    assert dashboard["retrieval_trace"]["engine"] == "rag_v2"

    # 2. Fast-track query
    res_fast = service.run_pipeline_sync(user_query="Top revenue")
    assert res_fast["status"] == "COMPLETED"

    # 3. Hybrid SQL/Metrics Preservation: valid SQL + absent promo code in RAG must NOT block quantitative analysis
    res_hybrid_preserve = service.run_pipeline_sync(
        user_query="Phân tích doanh thu bán hàng SQLite và kiểm tra mã TET2024FIX trong tài liệu thương hiệu"
    )
    assert res_hybrid_preserve["status"] == "COMPLETED"
    assert service.state.abstention is not None
    if not service.state.abstention.get("can_answer", True):
        assert service.state.abstention.get("hybrid_sql_preserved") is True
    assert "Doanh thu" in res_hybrid_preserve["report_markdown"] or "ASP" in res_hybrid_preserve["report_markdown"]

    # 4. Pure vector query on absent entity -> clean abstention without fabrication
    res_vector_abst = service.run_pipeline_sync(
        user_query="Kiểm tra brand guideline và nội dung tài liệu nội bộ về mã TET2024FIX"
    )
    assert res_vector_abst["status"] == "COMPLETED"
    assert service.state.abstention is not None
    assert service.state.abstention["can_answer"] is False
    assert "Abstention" in res_vector_abst["response_markdown"]

    # 5. SSE stream & /api/health contract check via TestClient
    monkeypatch.setattr(web_app, "PIPELINE", service)
    client = TestClient(web_app.app)
    health = client.get("/api/health").json()
    assert "retrieval" in health
    assert health["retrieval"]["rag_v2_enabled"] is True

    with client.stream("GET", "/api/stream/pipeline-status") as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
        assert "data: " in body
        assert "system_prompt" not in body
        assert "nvapi-" not in body


def test_bootstrap_refuses_protected_legacy_collections(tmp_path: Path):
    with pytest.raises(ValueError, match="protected legacy collection"):
        bootstrap_knowledge_v2(output_dir=tmp_path, collection_name="brand_knowledge")
    with pytest.raises(ValueError, match="protected legacy collection"):
        bootstrap_knowledge_v2(output_dir=tmp_path, collection_name="good_reports")
