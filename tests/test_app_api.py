import asyncio

import httpx

import app as app_module
from src.init_db import init_db
from src.obsidian.pipeline import ObsidianPipelineService
from src.obsidian.repository import DatabaseTool


def build_test_service(tmp_path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    init_db(str(db_path))
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")
    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    service = ObsidianPipelineService(repository=repo)
    monkeypatch.setattr(app_module, "DATABASE_PATH", db_path)
    monkeypatch.setattr(app_module, "PROCESSED_DATA_DIR", processed_dir)
    monkeypatch.setattr(app_module, "REPOSITORY", repo)
    monkeypatch.setattr(app_module, "PIPELINE", service)
    return service


async def _request(method: str, url: str, **kwargs):
    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.request(method, url, **kwargs)


def test_obsidian_api_endpoints(tmp_path, monkeypatch):
    service = build_test_service(tmp_path, monkeypatch)
    result = service.run_pipeline_sync(run_id="apitest01")

    health = asyncio.run(_request("GET", "/api/health"))
    status = asyncio.run(_request("GET", "/api/pipeline-status"))
    dashboard = asyncio.run(_request("GET", "/api/dashboard-data"))
    reports = asyncio.run(_request("GET", "/api/reports"))
    logs = asyncio.run(_request("GET", "/api/agent-logs"))
    run_history = asyncio.run(_request("GET", "/api/run-history"))
    status_stream = asyncio.run(_request("GET", "/api/stream/pipeline-status"))
    report = asyncio.run(_request("GET", f"/api/report/{reports.json()['reports'][0]['id']}"))

    assert health.status_code == 200
    assert status.status_code == 200
    assert dashboard.status_code == 200
    assert reports.status_code == 200
    assert logs.status_code == 200
    assert run_history.status_code == 200
    assert status_stream.status_code == 200
    assert status_stream.headers["content-type"].startswith("text/event-stream")
    assert report.status_code == 200
    assert status.json()["status"] == "COMPLETED"
    assert health.json()["status"] == "healthy"
    assert dashboard.json()["last_run"]["run_id"] == "apitest01"
    assert "kpi_cards" in dashboard.json()
    assert reports.json()["reports"][0]["filename"].endswith(".md")
    assert run_history.json()["runs"][0]["run_id"] == "apitest01"
    assert report.json()["content"].startswith("# Báo cáo Obsidian Marketing Intelligence")
    assert "### SWOT" in report.json()["content"]
    assert "- Tác động kỳ vọng:" in report.json()["content"]
    assert result["status"] == "COMPLETED"


def test_run_pipeline_endpoint_returns_queued(tmp_path, monkeypatch):
    service = build_test_service(tmp_path, monkeypatch)
    monkeypatch.setattr(service, "run_pipeline_async", lambda user_query=None: {"run_id": "queued001", "status": "queued"})

    response = asyncio.run(_request("POST", "/api/run-pipeline", json={"force": False}))

    assert response.status_code == 202
    assert response.json()["run_id"] == "queued001"
    assert response.json()["status"] == "queued"
