from __future__ import annotations

import concurrent.futures
from datetime import datetime

from src.core.repository import DatabaseTool
from src.core.schemas import AgentStatus, PipelineState
from src.core.utils.state_manager import PipelineStateManager
from src.init_db import init_db
from src.memory import (
    build_memory_context,
    count_signals_for_run,
    init_memory_db,
    log_run,
    mark_signal_resolved,
    read_signals,
    write_signal,
)


def test_memory_db_crud_and_concurrent_writes(tmp_path):
    memory_db = str(tmp_path / "memory.db")
    init_memory_db(memory_db)

    def worker(idx: int) -> str:
        return write_signal(
            insight_type="trend_alert",
            learning_content=f"Concurrent signal #{idx}",
            run_id="conc-run",
            severity="high" if idx % 2 == 0 else "medium",
            db_path=memory_db,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        results = list(executor.map(worker, range(10)))

    assert all("✅" in res for res in results)
    assert count_signals_for_run("conc-run", db_path=memory_db) == 10

    signals = read_signals(limit=20, db_path=memory_db)
    assert len(signals) == 10
    ctx = build_memory_context(limit=5, db_path=memory_db)
    assert "LEARNING SIGNALS" in ctx

    first_id = signals[0]["id"]
    assert mark_signal_resolved(first_id, db_path=memory_db) is True
    unresolved = read_signals(limit=20, only_unresolved=True, db_path=memory_db)
    assert len(unresolved) == 9

    log_run(
        run_id="conc-run",
        market_topic="Test Topic",
        report_filename="report_conc-run.md",
        report_length=1234,
        qa_passed=True,
        signals_written=10,
        duration_seconds=1.5,
        db_path=memory_db,
    )


def test_state_manager_recovery_marks_interrupted_running_as_failed(tmp_path):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    init_db(str(db_path))

    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    manager = PipelineStateManager(repo)
    manager.state = PipelineState(
        run_id="interrupted01",
        status="RUNNING",
        started_at=datetime.utcnow(),
        agent_status=[AgentStatus(name="Data Analyst Agent", status="running")],
    )
    manager.save_state()

    # Simulate backend restart by creating a new PipelineStateManager
    recovered = PipelineStateManager(repo)
    assert recovered.state.run_id == "interrupted01"
    assert recovered.state.status == "FAILED"
    assert "restart" in (recovered.state.error or "").lower()
    assert recovered.state.agent_status[0].status == "failed"
