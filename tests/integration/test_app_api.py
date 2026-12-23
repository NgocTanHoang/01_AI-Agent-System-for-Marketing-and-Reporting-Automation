import asyncio

import httpx

import app as app_module
from src.init_db import init_db
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def build_test_service(tmp_path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    chroma_dir = tmp_path / "chromadb"
    content_dir = tmp_path / "marketing_content"
    content_dir.mkdir()
    init_db(str(db_path))
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")
    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    kb = BrandKnowledgeDB(
        db_path=str(chroma_dir),
        content_dir=str(content_dir),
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


async def _request(method: str, url: str, **kwargs):
    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.request(method, url, **kwargs)


def test_core_api_endpoints(tmp_path, monkeypatch):
    service = build_test_service(tmp_path, monkeypatch)
    result = service.run_pipeline_sync(run_id="apitest01")

    health = asyncio.run(_request("GET", "/api/health"))
    status = asyncio.run(_request("GET", "/api/pipeline-status"))
    dashboard = asyncio.run(_request("GET", "/api/dashboard-data"))
    logs = asyncio.run(_request("GET", "/api/agent-logs"))
    run_history = asyncio.run(_request("GET", "/api/run-history"))
    reports = asyncio.run(_request("GET", "/api/reports"))
    status_stream = asyncio.run(_request("GET", "/api/stream/pipeline-status"))

    assert health.status_code == 200
    assert status.status_code == 200
    assert dashboard.status_code == 200
    assert logs.status_code == 200
    assert run_history.status_code == 200
    assert reports.status_code == 200
    assert status_stream.status_code == 200
    assert status_stream.headers["content-type"].startswith("text/event-stream")
    assert status.json()["status"] == "COMPLETED"
    assert status.json()["run_id"] == "apitest01"
    assert status.json()["response_markdown"]
    assert status.json()["artifact"] is None
    assert health.json()["status"] == "healthy"
    assert health.json()["processed_reports"] == 1
    assert dashboard.json()["last_run"]["run_id"] == "apitest01"
    assert dashboard.json()["charts"]
    assert dashboard.json()["last_run"]["report_path"]
    assert run_history.json()["runs"][0]["run_id"] == "apitest01"
    assert run_history.json()["runs"][0]["report_exists"] is True
    assert logs.json()["logs"]
    assert reports.json()["reports"]
    latest_report = reports.json()["reports"][0]
    report_payload = asyncio.run(_request("GET", f"/api/report/{latest_report['id']}"))
    assert report_payload.status_code == 200
    assert "AI Marketing Intelligence Report" in report_payload.json()["content"]
    assert result["status"] == "COMPLETED"
    assert result["response_markdown"]
    assert result["artifact"] is None
    assert result["report_markdown"]


def test_run_pipeline_endpoint_returns_queued(tmp_path, monkeypatch):
    service = build_test_service(tmp_path, monkeypatch)
    monkeypatch.setattr(service, "run_pipeline_async", lambda user_query=None: {"run_id": "queued001", "status": "queued"})

    response = asyncio.run(_request("POST", "/api/run-pipeline", json={"force": False}))

    assert response.status_code == 202
    assert response.json()["run_id"] == "queued001"
    assert response.json()["status"] == "queued"

