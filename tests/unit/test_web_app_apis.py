from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as web_app
from src.core.knowledge.taxonomy import KnowledgeOriginCategory, KnowledgeSourceTier, ReliabilityLevel
from src.core.llm import gateway as llm_gateway
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("MODEL_PROVIDER", "mock")
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-secret-value-must-never-leak")

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "marketing.db"
    init_db(str(db_path))

    repo = DatabaseTool(db_path=db_path, processed_dir=data_dir / "processed")
    pipeline = CorePipelineService(
        repository=repo,
        memory_db_path=data_dir / "memory.db",
        rag_v2_enabled=False,
    )
    monkeypatch.setattr(web_app, "DATA_DIR", data_dir)
    monkeypatch.setattr(web_app, "REPOSITORY", repo)
    monkeypatch.setattr(web_app, "PIPELINE", pipeline)
    return TestClient(web_app.app)


def test_knowledge_status_upload_transition_reindex_and_security(isolated_client: TestClient, tmp_path: Path):
    # Initial status must not create knowledge_lifecycle.db
    st0 = isolated_client.get("/api/knowledge/status")
    assert st0.status_code == 200
    assert st0.json()["lifecycle_db_exists"] is False
    assert not (tmp_path / "data" / "knowledge_lifecycle.db").exists()

    # Security: invalid extension rejected (400)
    bad_ext = isolated_client.post(
        "/api/knowledge/upload",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    # Security: path traversal rejected (400)
    trav = isolated_client.post(
        "/api/knowledge/upload",
        files={"file": ("../evil.txt", b"hello", "text/plain")},
    )
    assert trav.status_code == 400

    # Security: oversized file (>10MB) rejected (413)
    big_bytes = b"a" * (10 * 1024 * 1024 + 5)
    oversize = isolated_client.post(
        "/api/knowledge/upload",
        files={"file": ("large.txt", big_bytes, "text/plain")},
    )
    assert oversize.status_code == 413

    # Valid upload (.md)
    ok_up = isolated_client.post(
        "/api/knowledge/upload",
        files={"file": ("brand_notes.md", b"# Brand Notes\n\nDi Dong Viet focuses on trade-in and 0% installments.", "text/markdown")},
        data={"domain": "brand_management", "knowledge_type": "BEST_PRACTICE"},
    )
    assert ok_up.status_code == 200
    up_payload = ok_up.json()
    assert up_payload["ok"] is True
    source_id = up_payload["source_id"]
    assert up_payload["lifecycle_status"] == "DRAFT"

    # List & Detail
    listed = isolated_client.get("/api/knowledge/items", params={"q": "Brand Notes"})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    detail = isolated_client.get(f"/api/knowledge/items/{source_id}")
    assert detail.status_code == 200
    assert len(detail.json()["chunks"]) >= 1
    assert len(detail.json()["versions"]) == 1

    # Lifecycle transitions: submit -> verify -> publish
    for action, exp in [("submit_for_review", "PENDING_REVIEW"), ("verify", "VERIFIED"), ("publish", "PUBLISHED")]:
        tr = isolated_client.post(f"/api/knowledge/items/{source_id}/transition", json={"action": action})
        assert tr.status_code == 200
        assert tr.json()["lifecycle_status"] == exp

    # Reindex
    reidx = isolated_client.post("/api/knowledge/reindex")
    assert reidx.status_code == 200
    assert reidx.json()["overall_status"] == "SYNCED"

    # Quarantine invariant on LLM_GENERATED upload
    q_up = isolated_client.post(
        "/api/knowledge/upload",
        files={"file": ("llm_draft.txt", b"Speculative LLM note on Q4 trends.", "text/plain")},
        data={
            "source_tier": KnowledgeSourceTier.LLM_GENERATED.value,
            "origin_category": KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value,
            "reliability_level": ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value,
        },
    )
    assert q_up.status_code == 200
    assert q_up.json()["lifecycle_status"] == "QUARANTINED"
    q_verify = isolated_client.post(f"/api/knowledge/items/{q_up.json()['source_id']}/transition", json={"action": "verify"})
    assert q_verify.status_code == 400


def test_runs_list_detail_and_pin(isolated_client: TestClient):
    web_app.PIPELINE.run_pipeline_sync(run_id="run_api_01", user_query="Top revenue", analysis_mode="fast")
    listed = isolated_client.get("/api/runs", params={"limit": 10})
    assert listed.status_code == 200
    runs = listed.json()["runs"]
    assert any(r["run_id"] == "run_api_01" for r in runs)

    pin_res = isolated_client.patch("/api/runs/run_api_01/pin", json={"pinned": True})
    assert pin_res.status_code == 200
    assert pin_res.json()["pinned"] is True

    pinned_only = isolated_client.get("/api/runs", params={"pinned": True})
    assert pinned_only.status_code == 200
    assert len(pinned_only.json()["runs"]) == 1

    detail = isolated_client.get("/api/runs/run_api_01")
    assert detail.status_code == 200
    assert detail.json()["run_id"] == "run_api_01"
    assert detail.json()["pinned"] is True
    assert "dashboard_data" in detail.json()


def test_settings_get_redacts_secrets_and_put_validates(isolated_client: TestClient):
    res = isolated_client.get("/api/settings")
    assert res.status_code == 200
    raw_text = json.dumps(res.json())
    assert "nvapi-secret-value-must-never-leak" not in raw_text
    assert res.json()["providers"]["primary"]["api_key_configured"] is True
    assert res.json()["rag_v2_enabled"] is False

    upd = isolated_client.put(
        "/api/settings",
        json={"rag_v2_enabled": True, "retrieval_mode": "bm25", "top_k": 7, "default_language": "en"},
    )
    assert upd.status_code == 200
    assert upd.json()["rag_v2_enabled"] is True
    assert upd.json()["retrieval_mode"] == "bm25"
    assert upd.json()["top_k"] == 7
    assert upd.json()["default_language"] == "en"

    bad = isolated_client.put("/api/settings", json={"retrieval_mode": "invalid_mode", "top_k": 99})
    assert bad.status_code == 422


def test_settings_reach_gateway_and_subsequent_pipeline(
    isolated_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    pipeline = web_app.PIPELINE
    monkeypatch.setattr(llm_gateway, "resolve_task_chain", lambda *args, **kwargs: [])
    isolated_client.put("/api/settings", json={"mock_mode": False, "default_language": "en"}).raise_for_status()
    assert isolated_client.get("/api/model-info").json()["router"]["mock_mode"] is False
    result = pipeline.router.complete("probe", "", "", lambda: "fallback")
    assert result.provider == "fallback"

    isolated_client.put("/api/settings", json={"mock_mode": True}).raise_for_status()
    assert pipeline.router.complete("probe", "", "", lambda: "fixture").provider == "mock"
    prompts = []
    generate = pipeline.router.generate_structured

    def capture_prompt(**kwargs):
        prompts.append(kwargs["system_prompt"])
        return generate(**kwargs)

    monkeypatch.setattr(pipeline.router, "generate_structured", capture_prompt)
    save_artifacts = pipeline.repository.save_run_artifacts

    def save_while_running(**kwargs):
        assert pipeline.state.status == "RUNNING"
        response = isolated_client.put("/api/settings", json={"default_language": "vi"})
        assert response.status_code == 409
        return save_artifacts(**kwargs)

    monkeypatch.setattr(pipeline.repository, "save_run_artifacts", save_while_running)
    run = pipeline.run_pipeline_sync(user_query="Doanh thu bao nhiêu?", analysis_mode="fast", data_source="sql")
    assert any("Write narrative output in English." in prompt for prompt in prompts)
    assert run["response_markdown"].startswith("### Quick response")

    isolated_client.put(
        "/api/settings", json={"rag_v2_enabled": True, "retrieval_mode": "bm25", "top_k": 7}
    ).raise_for_status()
    requests = []

    class CaptureService:
        def query_grounded_with_trace(self, request, **kwargs):
            requests.append(request)
            raise RuntimeError("end of retrieval probe")

    monkeypatch.setattr(pipeline.retrieval_gateway, "_get_rag_service", CaptureService)
    pipeline.router_agent._search_vector_with_bundle("attribution")
    pipeline.retrieval_gateway.retrieve_for_agent("Data Analyst Agent", "attribution")
    assert [(request.retrieval_mode, request.top_k) for request in requests] == [("bm25", 7), ("bm25", 7)]
