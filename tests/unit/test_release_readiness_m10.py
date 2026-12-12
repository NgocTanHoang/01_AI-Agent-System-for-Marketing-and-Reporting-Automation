from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

import app as app_mod
from src.config import APP_VERSION, PROJECT_ROOT, validate_runtime_environment
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.rag.reliability import main as reliability_cli
from src.rag.bm25 import BM25OkapiIndex
from src.rag.lifecycle_store import CanonicalKnowledgeStore
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _build_client(tmp_path: Path, monkeypatch, *, with_dist: bool = True) -> TestClient:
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
    monkeypatch.setenv("SERVE_FRONTEND_DIST", "true")

    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    kb = BrandKnowledgeDB(db_path=str(chroma_dir), content_dir=str(content_dir), embedding_fn=SimpleHashEmbeddingFunction())
    svc = CorePipelineService(repository=repo, knowledge_db=kb, memory_db_path=tmp_path / "memory.db")

    dist_dir = tmp_path / "frontend_dist"
    if with_dist:
        (dist_dir / "assets").mkdir(parents=True)
        (dist_dir / "index.html").write_text("<html><body>Marketing AI SPA</body></html>", encoding="utf-8")
        (dist_dir / "assets" / "test.js").write_text("console.log('ok');", encoding="utf-8")

    monkeypatch.setattr(app_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app_mod, "DATABASE_PATH", db_path)
    monkeypatch.setattr(app_mod, "REPOSITORY", repo)
    monkeypatch.setattr(app_mod, "PIPELINE", svc)
    monkeypatch.setattr(app_mod, "FRONTEND_DIST_DIR", dist_dir)
    app_mod.RATE_LIMITER.reset()
    return TestClient(app_mod.app)


def test_env_example_contains_required_keys_and_no_real_secrets():
    env_example = PROJECT_ROOT / ".env.example"
    assert env_example.exists()
    content = env_example.read_text(encoding="utf-8")
    for key in (
        "ENABLE_MOCK_LLM",
        "RAG_V2_ENABLED",
        "NVIDIA_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "ALLOWED_ORIGINS",
        "DATA_DIR",
        "LOG_LEVEL",
    ):
        assert f"{key}=" in content
    for forbidden in ("nvapi-", "gsk_", "sk-or-"):
        assert forbidden not in content


def test_validate_runtime_environment_modes_and_warnings(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))

    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.delenv("RAG_V2_ENABLED", raising=False)
    res_mock = validate_runtime_environment(
        settings={"retrieval": {"rag_v2_enabled": False}},
        data_dir=tmp_path,
        database_path=db_path,
    )
    assert res_mock["ok"] is True
    assert res_mock["version"] == APP_VERSION
    assert res_mock["mode"] == "mock"

    # Live mode with no keys -> error
    monkeypatch.setenv("ENABLE_MOCK_LLM", "false")
    for k in ("NVIDIA_NIM_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    res_live = validate_runtime_environment(
        settings={"retrieval": {"rag_v2_enabled": False}},
        data_dir=tmp_path,
        database_path=db_path,
    )
    assert res_live["ok"] is False
    assert any("requires at least one LLM provider API key" in e for e in res_live["errors"])

    # RAG v2 enabled without knowledge_lifecycle.db -> warning
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("RAG_V2_ENABLED", "true")
    res_rag = validate_runtime_environment(
        settings={"retrieval": {"rag_v2_enabled": True}},
        data_dir=tmp_path,
        database_path=db_path,
    )
    assert any("bootstrap" in w for w in res_rag["warnings"])


def test_health_and_readiness_endpoints(tmp_path: Path, monkeypatch):
    client = _build_client(tmp_path, monkeypatch, with_dist=True)

    health = client.get("/api/health")
    assert health.status_code == 200
    h = health.json()
    assert h["version"] == APP_VERSION
    assert h["mode"] == "mock"
    assert h["database_ok"] is True
    assert h["frontend_dist_ready"] is True

    ready = client.get("/api/ready")
    assert ready.status_code == 200
    r = ready.json()
    assert r["status"] == "ready"
    assert r["version"] == APP_VERSION
    assert r["databases"]["marketing_db_exists"] is True
    assert r["frontend_dist_ready"] is True
    assert "rag_v2_enabled" in r["retrieval"]


def test_readiness_checks_default_paths_and_enabled_storage(tmp_path: Path, monkeypatch):
    client = _build_client(tmp_path, monkeypatch, with_dist=False)
    monkeypatch.setattr(app_mod.PIPELINE, "memory_db_path", None)
    monkeypatch.delenv("RAG_V2_ENABLED", raising=False)
    assert client.get("/api/ready").json()["databases"]["memory_db_exists"] is False
    assert not (tmp_path / "memory.db").exists()

    monkeypatch.setenv("REQUIRE_FRONTEND_DIST", "true")
    assert client.get("/api/ready").status_code == 503
    assert client.get("/api/health").json()["frontend_dist_ready"] is False
    monkeypatch.delenv("REQUIRE_FRONTEND_DIST")

    client.put("/api/settings", json={"rag_v2_enabled": True, "retrieval_mode": "bm25"}).raise_for_status()
    assert client.get("/api/ready").status_code == 503
    assert client.get("/api/health").json()["status"] == "degraded"
    assert not (tmp_path / "knowledge_lifecycle.db").exists()
    CanonicalKnowledgeStore(db_path=tmp_path / "knowledge_lifecycle.db")
    BM25OkapiIndex().build([{"chunk_id": "c1", "content": "marketing attribution"}]).save(
        tmp_path / "chromadb" / "bm25_index_v2.json"
    )
    ready = client.get("/api/ready")
    assert ready.status_code == 200
    assert ready.json()["retrieval"]["bm25_index_ready"] is True
    client.put("/api/settings", json={"retrieval_mode": "dense"}).raise_for_status()
    assert client.get("/api/ready").status_code == 503


def test_single_server_static_frontend_serving_and_api_404(tmp_path: Path, monkeypatch):
    client = _build_client(tmp_path, monkeypatch, with_dist=True)

    # API / JSON clients receive JSON on /
    root_json = client.get("/", headers={"Accept": "application/json"})
    assert root_json.status_code == 200
    assert root_json.json()["status"] == "online"

    # Browser clients receive SPA index.html
    root_html = client.get("/", headers={"Accept": "text/html"})
    assert root_html.status_code == 200
    assert "Marketing AI SPA" in root_html.text

    # Static asset served
    asset = client.get("/assets/test.js")
    assert asset.status_code == 200
    assert "console.log('ok')" in asset.text

    # SPA route fallback
    spa = client.get("/dashboard/overview")
    assert spa.status_code == 200
    assert "Marketing AI SPA" in spa.text

    # API routes never fall back to index.html
    api_miss = client.get("/api/does_not_exist")
    assert api_miss.status_code == 404


def test_reliability_cli_backup_verify_restore(tmp_path: Path, capsys):
    data_dir = tmp_path / "data"
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True)
    db_path = raw_dir / "marketing_intelligence.db"
    init_db(str(db_path))
    capsys.readouterr()

    backup_dir = tmp_path / "backups"
    assert reliability_cli(["backup", "--data-dir", str(data_dir), "--backup-dir", str(backup_dir)]) == 0
    out_bak = json.loads(capsys.readouterr().out)
    assert out_bak["ok"] is True
    assert "marketing_db" in out_bak["entries"]

    assert reliability_cli(["verify", "--data-dir", str(data_dir)]) == 0
    out_ver = json.loads(capsys.readouterr().out)
    assert out_ver["ok"] is True

    assert reliability_cli(["restore", "--data-dir", str(data_dir), "--backup-dir", str(backup_dir)]) == 0
    out_res = json.loads(capsys.readouterr().out)
    assert out_res["ok"] is True
