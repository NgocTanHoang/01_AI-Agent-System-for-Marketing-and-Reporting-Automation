from __future__ import annotations

import io
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as app_mod
from src.core.repository import DatabaseTool
from src.memory import init_memory_db, list_run_history_records, log_run


def test_sqlite_foreign_keys_and_connection_hygiene(tmp_path: Path):
    temp_db = tmp_path / "marketing_copy.db"
    shutil.copy2(app_mod.REPOSITORY.db_path, temp_db)

    repo = DatabaseTool(db_path=temp_db, processed_dir=tmp_path / "processed")
    with closing(repo._connect(read_only=True)) as conn:
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    assert fk == 1

    mem_db = tmp_path / "memory_test.db"
    init_memory_db(str(mem_db))
    log_run(run_id="mem001", user_query="Kiểm thử WAL", db_path=str(mem_db))
    rows = list_run_history_records(limit=5, db_path=str(mem_db))
    assert any(r["run_id"] == "mem001" for r in rows)

    with closing(sqlite3.connect(str(mem_db))) as conn:
        jm = conn.execute("PRAGMA journal_mode").fetchone()[0]
        bt = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    assert str(jm).lower() == "wal"
    assert bt >= 0

    # Verify no lingering open file handles prevent unlinking on Windows
    mem_db.unlink()
    assert not mem_db.exists()


def test_dynamic_sql_guardrails_and_timeout(tmp_path: Path):
    temp_db = tmp_path / "marketing_copy.db"
    shutil.copy2(app_mod.REPOSITORY.db_path, temp_db)
    repo = DatabaseTool(db_path=temp_db, processed_dir=tmp_path / "processed")

    for bad_sql in (
        "ATTACH DATABASE ':memory:' AS x",
        "DETACH DATABASE main",
        "PRAGMA table_info(sales)",
        "DELETE FROM sales",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM sales -- comment",
    ):
        with pytest.raises(ValueError):
            repo.execute_safe_query(bad_sql)

    heavy_sql = (
        "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt WHERE x < 10000000) "
        "SELECT COUNT(*) AS total FROM cnt"
    )
    # Note: validate_dynamic_query requires SELECT at start; test direct CTE timeout or heavy cross join
    cross_sql = (
        "SELECT COUNT(*) AS total FROM sales a, sales b LIMIT 1"
    )
    with pytest.raises(ValueError, match="timeout"):
        repo.execute_safe_query(cross_sql, timeout_seconds=0.01)


def test_path_traversal_and_invalid_upload_metadata(tmp_path: Path):
    repo = DatabaseTool(db_path=app_mod.REPOSITORY.db_path, processed_dir=tmp_path / "processed")
    assert repo.load_dashboard_artifact("../../etc/passwd") is None
    assert repo.load_agent_logs("..\\..\\secret") == []

    client = TestClient(app_mod.app)
    assert client.get("/api/report/bad..id").status_code == 400
    assert client.get("/api/report/bad..id/pdf").status_code == 400
    for bad_report in ("dir%2Ffile", "dir%5Cfile"):
        assert client.get(f"/api/report/{bad_report}").status_code in (400, 404)
        assert client.get(f"/api/report/{bad_report}/pdf").status_code in (400, 404)

    r_run = client.get("/api/runs/bad..run")
    assert r_run.status_code == 400

    r_upload = client.post(
        "/api/knowledge/upload",
        files={"file": ("note.txt", io.BytesIO(b"hello world content"), "text/plain")},
        data={"domain": "invalid_domain_xyz"},
    )
    assert r_upload.status_code == 422


def test_settings_reports_all_configured_providers(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "test-nvidia")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq")
    monkeypatch.setenv("CEREBRAS_API_KEY", "test-cerebras")

    client = TestClient(app_mod.app)
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    providers = data["providers"]
    assert providers["primary"]["api_key_configured"] is True
    assert providers["backup"]["api_key_configured"] is True
    fb_names = {item["provider"]: item["api_key_configured"] for item in providers["fallbacks"]}
    assert fb_names.get("OpenRouter") is True
    assert fb_names.get("Groq") is True
    assert fb_names.get("Cerebras") is True
    serialized = str(data)
    for secret in ("test-nvidia", "test-openrouter", "test-groq", "test-cerebras"):
        assert secret not in serialized
