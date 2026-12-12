from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as app_mod
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.observability.tracer import JSONLTraceLogger, PipelineTraceRecord
from src.rag.reliability import (
    check_sqlite_integrity,
    create_backup_snapshot,
    restore_backup_snapshot,
    verify_rag_storage_consistency,
)
from src.rag.service import KnowledgeRAGService
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _build_client(tmp_path: Path, monkeypatch) -> tuple[TestClient, CorePipelineService]:
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    chroma_dir = tmp_path / "chromadb"
    chroma_dir.mkdir()
    content_dir = tmp_path / "marketing_content"
    content_dir.mkdir()
    init_db(str(db_path))

    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")

    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    kb = BrandKnowledgeDB(db_path=str(chroma_dir), content_dir=str(content_dir), embedding_fn=SimpleHashEmbeddingFunction())
    svc = CorePipelineService(repository=repo, knowledge_db=kb, memory_db_path=tmp_path / "memory.db")

    monkeypatch.setattr(app_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app_mod, "REPOSITORY", repo)
    monkeypatch.setattr(app_mod, "PIPELINE", svc)
    app_mod.RATE_LIMITER.reset()
    return TestClient(app_mod.app), svc


def test_jsonl_trace_emission_and_secret_redaction(tmp_path: Path):
    trace_dir = tmp_path / "traces"
    logger = JSONLTraceLogger(trace_dir=trace_dir, max_bytes=2048)

    rec = PipelineTraceRecord(
        request_id="req-abc-123",
        run_id="run001",
        status="COMPLETED",
        user_query="Doanh thu theo khu vuc Bearer sk-SECRET1234567890",
        route="sql",
        analysis_mode="fast",
        data_source="auto",
        agent_execution_trace=[{"name": "Data Analyst Agent", "status": "completed", "latency_ms": 12}],
        tool_execution_trace=[{"tool_name": "compute_metrics", "ok": True, "latency_ms": 5}],
        knowledge_ids_used=["src_brand_01", "metric.asp"],
        latency_ms=42,
        usage_metrics={"estimated_total": 250},
        cost_estimate_usd=0.0,
    )
    out_path = logger.emit(rec)
    assert out_path.exists()
    raw_text = out_path.read_text(encoding="utf-8")
    assert "sk-SECRET1234567890" not in raw_text

    parsed = logger.read_recent(limit=5)
    assert len(parsed) == 1
    assert parsed[0]["request_id"] == "req-abc-123"
    assert parsed[0]["run_id"] == "run001"
    assert parsed[0]["knowledge_ids_used"] == ["src_brand_01", "metric.asp"]
    assert parsed[0]["latency_ms"] == 42
    assert parsed[0]["usage_metrics"]["estimated_total"] == 250

    # Pipeline sync run emits trace cleanly into isolated processed/traces
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")
    kb = BrandKnowledgeDB(db_path=str(tmp_path / "chroma"), content_dir=str(tmp_path / "mc"), embedding_fn=SimpleHashEmbeddingFunction())
    svc = CorePipelineService(repository=repo, knowledge_db=kb, memory_db_path=tmp_path / "memory.db")
    res = svc.run_pipeline_sync(user_query="Tong quan doanh thu", analysis_mode="fast", request_id="req-pipe-99")
    assert res["status"] == "COMPLETED"
    pipe_traces = svc.trace_logger.read_recent(limit=5)
    assert len(pipe_traces) == 1
    assert pipe_traces[0]["request_id"] == "req-pipe-99"
    assert pipe_traces[0]["run_id"] == res["run_id"]


def test_request_id_propagation_and_standardized_errors(tmp_path: Path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)

    res_ok = client.get("/api/health", headers={"X-Request-ID": "trace-health-01"})
    assert res_ok.status_code == 200
    assert res_ok.headers["X-Request-ID"] == "trace-health-01"

    res_404 = client.get("/api/report/nonexistent_report_id", headers={"X-Request-ID": "trace-404-01"})
    assert res_404.status_code == 404
    assert res_404.headers["X-Request-ID"] == "trace-404-01"
    body = res_404.json()
    assert body["detail"] == "Report not found."
    assert body["request_id"] == "trace-404-01"
    assert body["error_code"] == "HTTP_404"


def test_backup_restore_integrity_and_failed_ingestion_recovery(tmp_path: Path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)

    # Seed lifecycle DB + BM25 index via real API
    up = client.post(
        "/api/knowledge/upload",
        files={"file": ("policy.md", b"# Policy\n\nAll marketing metrics must cite verified sources.", "text/markdown")},
    )
    assert up.status_code == 200
    sid = up.json()["source_id"]
    assert client.post(f"/api/knowledge/items/{sid}/transition", json={"action": "submit_for_review", "actor": "ops", "reason": "r"}).status_code == 200
    assert client.post(f"/api/knowledge/items/{sid}/transition", json={"action": "verify", "actor": "ops", "reason": "v"}).status_code == 200
    assert client.post(f"/api/knowledge/items/{sid}/transition", json={"action": "publish", "actor": "ops", "reason": "p"}).status_code == 200
    assert client.post("/api/knowledge/reindex").status_code == 200

    lifecycle_db = tmp_path / "knowledge_lifecycle.db"
    bm25_file = tmp_path / "chromadb" / "bm25_index_v2.json"
    consistency = verify_rag_storage_consistency(lifecycle_db=lifecycle_db, bm25_index=bm25_file)
    assert consistency["ok"] is True

    # Failed ingestion does not corrupt existing lifecycle store
    bad = client.post("/api/knowledge/upload", files={"file": ("bad.md", b"MZ\x90\x00corrupt", "text/markdown")})
    assert bad.status_code == 400
    assert check_sqlite_integrity(lifecycle_db)["ok"] is True

    # Backup snapshot
    backup_dir = tmp_path / "backup_snap"
    manifest = create_backup_snapshot(
        sources={
            "marketing_db": tmp_path / "marketing.db",
            "lifecycle_db": lifecycle_db,
            "bm25": bm25_file,
        },
        backup_dir=backup_dir,
    )
    assert "lifecycle_db" in manifest["entries"]

    # Corrupt checksum test: tampering with backup file raises ValueError without touching targets
    tampered_bm25 = backup_dir / "bm25_index_v2.json"
    orig_bytes = tampered_bm25.read_bytes()
    tampered_bm25.write_bytes(b"{}")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        restore_backup_snapshot(
            backup_dir,
            target_map={"lifecycle_db": lifecycle_db, "bm25": bm25_file},
        )
    tampered_bm25.write_bytes(orig_bytes)

    # Corrupt target then restore cleanly
    bm25_file.write_text("CORRUPTED", encoding="utf-8")
    restored = restore_backup_snapshot(
        backup_dir,
        target_map={"marketing_db": tmp_path / "marketing.db", "lifecycle_db": lifecycle_db, "bm25": bm25_file},
    )
    assert restored["ok"] is True
    assert verify_rag_storage_consistency(lifecycle_db=lifecycle_db, bm25_index=bm25_file)["ok"] is True


def test_sse_stream_terminates_cleanly_when_completed(tmp_path: Path, monkeypatch):
    client, svc = _build_client(tmp_path, monkeypatch)
    res = svc.run_pipeline_sync(user_query="Tong quan doanh thu", analysis_mode="fast")
    with client.stream("GET", f"/api/stream/pipeline-status?run_id={res['run_id']}") as stream:
        assert stream.status_code == 200
        lines = [ln for ln in stream.iter_lines() if ln.startswith("data: ")]
        assert len(lines) >= 1
        payload = json.loads(lines[-1][len("data: ") :])
        assert payload["status"] == "COMPLETED"
