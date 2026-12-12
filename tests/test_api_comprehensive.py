from __future__ import annotations

import asyncio
import json

import httpx

import app as app_module
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _setup_isolated_app(tmp_path, monkeypatch, with_db: bool = True):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir(exist_ok=True)
    if with_db:
        init_db(str(db_path))

    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")
    monkeypatch.setenv("ENABLE_VECTOR_HEALTHCHECK", "false")

    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    kb = BrandKnowledgeDB(
        db_path=str(tmp_path / "chromadb"),
        content_dir=str(tmp_path / "empty_content"),
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    service = CorePipelineService(
        repository=repo,
        knowledge_db=kb,
        memory_db_path=tmp_path / "memory.db",
    )
    monkeypatch.setattr(app_module, "DATABASE_PATH", db_path)
    monkeypatch.setattr(app_module, "PROCESSED_DATA_DIR", processed_dir)
    monkeypatch.setattr(app_module, "REPOSITORY", repo)
    monkeypatch.setattr(app_module, "PIPELINE", service)
    return service


async def _req(method: str, url: str, **kwargs):
    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.request(method, url, **kwargs)


def test_root_health_and_model_info(tmp_path, monkeypatch):
    _setup_isolated_app(tmp_path, monkeypatch)
    root = asyncio.run(_req("GET", "/"))
    health = asyncio.run(_req("GET", "/api/health"))
    model_info = asyncio.run(_req("GET", "/api/model-info"))

    assert root.status_code == 200
    assert root.json()["status"] == "online"

    assert health.status_code == 200
    h_json = health.json()
    assert h_json["status"] == "healthy"
    assert h_json["database_exists"] is True
    assert h_json["checks"]["schema_valid"] is True
    assert h_json["mock_mode"] is True

    assert model_info.status_code == 200
    m_json = model_info.json()
    assert "primary_model" in m_json
    assert "backup_provider" in m_json
    assert m_json["router"]["mock_mode"] is True


def test_empty_state_and_not_found_handling(tmp_path, monkeypatch):
    _setup_isolated_app(tmp_path, monkeypatch)

    dashboard = asyncio.run(_req("GET", "/api/dashboard-data"))
    reports = asyncio.run(_req("GET", "/api/reports"))
    missing_report = asyncio.run(_req("GET", "/api/report/nonexistent_id_999"))
    logs_missing = asyncio.run(_req("GET", "/api/agent-logs?run_id=does_not_exist"))
    history = asyncio.run(_req("GET", "/api/run-history?limit=999"))

    assert dashboard.status_code == 200
    assert dashboard.json()["kpi_cards"] == []
    assert reports.status_code == 200
    assert reports.json()["reports"] == []
    assert missing_report.status_code == 404
    assert logs_missing.status_code == 200
    assert logs_missing.json()["logs"] == []
    assert history.status_code == 200
    assert history.json()["runs"] == []


def test_run_pipeline_validation_conflict_and_legacy_endpoints(tmp_path, monkeypatch):
    service = _setup_isolated_app(tmp_path, monkeypatch)

    bad_payload = asyncio.run(_req("POST", "/api/run-pipeline", json={"force": "not-a-bool"}))
    assert bad_payload.status_code == 422

    service.state.status = "RUNNING"
    conflict = asyncio.run(_req("POST", "/api/run-pipeline", json={"force": False, "user_query": "test"}))
    assert conflict.status_code == 409

    service.state.status = "IDLE"
    result = service.run_pipeline_sync(run_id="api_full1", user_query="Analyze top campaigns and create strategy")
    assert result["status"] == "COMPLETED"

    legacy_logs = asyncio.run(_req("GET", "/api/pipeline-logs?run_id=api_full1"))
    legacy_posts = asyncio.run(_req("GET", "/api/social-posts"))
    legacy_kpis = asyncio.run(_req("GET", "/api/kpi-summary"))
    assert legacy_logs.status_code == 200 and len(legacy_logs.json()["logs"]) > 0
    assert legacy_posts.status_code == 200 and "posts" in legacy_posts.json()
    assert legacy_kpis.status_code == 200 and len(legacy_kpis.json()["kpi_cards"]) > 0

    sse_status = asyncio.run(_req("GET", "/api/stream/pipeline-status?run_id=api_full1"))
    assert sse_status.status_code == 200
    assert sse_status.headers["content-type"].startswith("text/event-stream")
    first_line = sse_status.text.strip().splitlines()[0]
    assert first_line.startswith("data: ")
    parsed = json.loads(first_line[len("data: "):])
    assert parsed["run_id"] == "api_full1"
    assert parsed["status"] == "COMPLETED"
