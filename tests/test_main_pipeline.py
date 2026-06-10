from pathlib import Path

import main as main_module

from src.init_db import init_db
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool


def test_ensure_signal_updates_uses_current_run_id(monkeypatch):
    captured = []

    monkeypatch.setattr(main_module, "load_pipeline_settings", lambda: {
        "pipeline": {"signal_recent_window_minutes": 10}
    })
    monkeypatch.setattr(main_module, "count_signals_for_run", lambda run_id, minutes: 0)
    monkeypatch.setattr(
        main_module,
        "build_signal_fallback_entries",
        lambda report_content: [
            {"insight_type": "low_performer", "learning_content": "lp"},
            {"insight_type": "budget_realloc", "learning_content": "br"},
            {"insight_type": "trend_alert", "learning_content": "ta"},
        ],
    )
    monkeypatch.setattr(
        main_module,
        "write_signal",
        lambda insight_type, learning_content, run_id="": captured.append((insight_type, learning_content, run_id)) or "âœ“ ok",
    )

    assert main_module._ensure_signal_updates("demo", run_id="run-123") == 3
    assert all(item[2] == "run-123" for item in captured)


def test_mock_pipeline_persists_report_and_dashboard(tmp_path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    init_db(str(db_path))

    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")

    service = CorePipelineService(repository=DatabaseTool(db_path=db_path, processed_dir=processed_dir))
    result = service.run_pipeline_sync(run_id="mockrun1")

    assert result["status"] == "COMPLETED"
    assert result["artifact"] is None
    assert "###" in result["response_markdown"]
    assert "AI Marketing Intelligence Report" in result["report_markdown"]
    assert service.state.report_path is not None
    assert service.state.dashboard_path is not None
    assert Path(service.state.report_path).name.startswith("report_mockrun1_")
    assert "agent_traces" in service.state.dashboard_path
    assert Path(service.state.report_path).exists()
    assert Path(service.state.dashboard_path).exists()


def test_latest_persisted_dashboard_survives_failed_run(tmp_path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    init_db(str(db_path))

    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")

    service = CorePipelineService(repository=DatabaseTool(db_path=db_path, processed_dir=processed_dir))
    service.run_pipeline_sync(run_id="okrun001")
    latest_success_dashboard = service.get_dashboard_data()

    def explode(*args, **kwargs):
        raise RuntimeError("simulated downstream failure")

    monkeypatch.setattr(service.router_agent, "gather_evidence", explode)

    try:
        service.run_pipeline_sync(run_id="fail001")
    except RuntimeError:
        pass
    else:
        raise AssertionError("pipeline should fail in this test")

    fallback_dashboard = service.get_dashboard_data()

    assert service.get_status().status == "FAILED"
    assert latest_success_dashboard["last_run"]["run_id"] == "okrun001"
    assert fallback_dashboard["last_run"]["run_id"] == "okrun001"

