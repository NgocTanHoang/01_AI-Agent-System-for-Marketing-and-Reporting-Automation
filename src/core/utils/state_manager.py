from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.repository import DatabaseTool
from src.core.schemas import AgentLogEntry, AgentStatus, ArtifactPayload, DashboardData, PipelineState
from src.core.utils.string_cleaner import clean_display_text
from src.core.utils.redaction import (
    _SECRET_TEXT_PATTERNS,
    _SENSITIVE_KEY_TERMS,
    redact_sensitive_text,
    sanitize_structured_payload,
)

logger = logging.getLogger("core_pipeline")


class PipelineStateManager:
    """Manages restoration, saving, history retrieval, and status tracking for Pipeline run states."""

    def __init__(self, repository: DatabaseTool) -> None:
        self.repository = repository
        self.state = PipelineState()
        self.agent_logs: list[AgentLogEntry] = []
        self.state_file = self.repository.processed_dir / "pipeline_state.json"
        self.legacy_state_files = [
            self.repository.processed_dir / "core_pipeline_state.json",
            self.repository.processed_dir / "obsidian_pipeline_state.json",
        ]
        self.restore_state()

    def path_in_processed_dir(self, path_value: str | None) -> bool:
        if not path_value:
            return False
        try:
            return Path(path_value).resolve().is_relative_to(self.repository.processed_dir.resolve())
        except Exception:
            return False

    def load_dashboard_payload(self, run_id: str) -> dict[str, Any] | None:
        return self.repository.load_dashboard_artifact(run_id)

    def latest_persisted_run(self) -> dict[str, Any] | None:
        runs = self.repository.list_runs(limit=20)
        if not runs:
            return None
        for run in runs:
            if run.get("status", "").upper() == "COMPLETED":
                return run
        return runs[0]

    def restore_latest_persisted_run(self) -> bool:
        latest = self.latest_persisted_run()
        if not latest:
            return False
        dashboard_payload = self.load_dashboard_payload(latest["run_id"])
        if not dashboard_payload:
            return False

        last_run = dashboard_payload.get("last_run", {})
        started_at = last_run.get("started_at")
        completed_at = last_run.get("completed_at")
        self.state = PipelineState(
            run_id=latest["run_id"],
            status=str(latest.get("status", "COMPLETED")).upper(),
            started_at=datetime.fromisoformat(started_at) if started_at else None,
            completed_at=datetime.fromisoformat(completed_at) if completed_at else None,
            report_path=latest.get("report_path"),
            dashboard_path=str(self.repository.runs_dir / f"{latest['run_id']}_dashboard.json"),
            error=None,
            agent_status=[AgentStatus.model_validate(item) for item in dashboard_payload.get("agent_status", [])],
            route_trace=dashboard_payload.get("route_trace", {}),
            response_markdown=dashboard_payload.get("response_markdown"),
            artifact=ArtifactPayload.model_validate(dashboard_payload["artifact"]) if dashboard_payload.get("artifact") else None,
        )
        self.save_state()
        return True

    def ensure_persisted_state(self) -> None:
        if self.state.status in {"RUNNING", "FAILED"}:
            return
        if self.state.run_id and self.path_in_processed_dir(self.state.dashboard_path) and Path(self.state.dashboard_path).exists():
            return
        self.restore_latest_persisted_run()

    def restore_state(self) -> None:
        state_path = self.state_file if self.state_file.exists() else next((path for path in self.legacy_state_files if path.exists()), None)
        if state_path is None:
            self.restore_latest_persisted_run()
            return
        try:
            restored = PipelineState.model_validate_json(state_path.read_text(encoding="utf-8"))
            if restored.status == "RUNNING":
                restored.status = "FAILED"
                restored.completed_at = datetime.utcnow()
                restored.error = "Pipeline state was restored after process restart during an active run."
                for agent in restored.agent_status:
                    if agent.status == "running":
                        agent.status = "failed"
                        agent.error = restored.error
            self.state = restored
            self.ensure_persisted_state()
            if self.state.run_id:
                self.agent_logs = [
                    AgentLogEntry.model_validate(item)
                    for item in self.get_agent_logs(run_id=self.state.run_id)
                ]
        except Exception as exc:
            logger.warning("Failed to restore pipeline state from %s: %s", self.state_file, exc)
            self.restore_latest_persisted_run()

    def save_state(self) -> None:
        self.state_file.write_text(
            self.state.model_dump_json(indent=2),
            encoding="utf-8",
        )

    def log_agent(self, run_id: str, agent_name: str, status: str, message: str) -> None:
        safe_message = clean_display_text(redact_sensitive_text(message))
        entry = AgentLogEntry(
            run_id=run_id,
            agent_name=agent_name,
            status=status,
            message=safe_message,
        )
        self.agent_logs.append(entry)
        logger.info("[%s] %s: %s", agent_name, status, safe_message)

    def set_agent_status(self, name: str, status: str, **kwargs: Any) -> None:
        sanitized_kwargs: dict[str, Any] = {}
        for key, value in kwargs.items():
            if key == "structured_data":
                sanitized_kwargs[key] = sanitize_structured_payload(value)
            elif key in {"summary", "error"} and isinstance(value, str):
                sanitized_kwargs[key] = clean_display_text(redact_sensitive_text(value))
            else:
                sanitized_kwargs[key] = value
        existing = next((item for item in self.state.agent_status if item.name == name), None)
        if existing is None:
            agent = AgentStatus(name=name, status=status, **sanitized_kwargs)
            self.state.agent_status.append(agent)
        else:
            existing.status = status
            for key, value in sanitized_kwargs.items():
                setattr(existing, key, value)
            existing.updated_at = datetime.utcnow()
        self.save_state()

    def get_status(self) -> PipelineState:
        self.ensure_persisted_state()
        return self.state

    def get_agent_logs(self, run_id: str | None = None) -> list[dict[str, Any]]:
        records = self.agent_logs
        if run_id:
            records = [item for item in records if item.run_id == run_id]
        if records:
            return [item.model_dump(mode="json") for item in records]

        target_run = run_id or self.state.run_id
        if not target_run:
            return []
        return self.repository.load_agent_logs(target_run)

    def get_dashboard_data(self, run_id: str | None = None) -> dict[str, Any]:
        self.ensure_persisted_state()
        target_run = run_id
        if not target_run:
            if self.state.status == "COMPLETED" and self.state.run_id:
                target_run = self.state.run_id
            else:
                latest = self.latest_persisted_run()
                target_run = latest["run_id"] if latest else self.state.run_id
        if not target_run:
            return DashboardData(
                kpi_cards=[],
                charts={},
                agent_status=[],
                insights=[],
                recommendations=[],
                last_run={},
                route_trace={},
            ).model_dump(mode="json")

        dashboard_payload = self.load_dashboard_payload(target_run)
        if dashboard_payload:
            return dashboard_payload

        if self.state.run_id == target_run and self.state.artifact and self.state.artifact.type == "chart":
            return DashboardData(
                kpi_cards=self.state.artifact.kpi_cards,
                charts=self.state.artifact.charts,
                agent_status=self.state.agent_status,
                insights=[self.state.response_markdown] if self.state.response_markdown else [],
                recommendations=[],
                last_run={
                    "run_id": target_run,
                    "status": self.state.status,
                    "started_at": self.state.started_at.isoformat() if self.state.started_at else None,
                    "completed_at": self.state.completed_at.isoformat() if self.state.completed_at else None,
                    "report_path": None,
                },
                route_trace=self.state.route_trace,
            ).model_dump(mode="json")

        return DashboardData(
            kpi_cards=[],
            charts={},
            agent_status=self.state.agent_status,
            insights=[self.state.response_markdown] if self.state.response_markdown else [],
            recommendations=[],
            last_run={"run_id": target_run, "status": self.state.status},
            route_trace=self.state.route_trace,
        ).model_dump(mode="json")

    def get_run_history(self, limit: int = 20) -> list[dict[str, Any]]:
        runs = self.repository.list_runs(limit=limit)
        current_run = None
        if self.state.run_id and self.state.status in {"COMPLETED", "FAILED"}:
            current_run = {
                "run_id": self.state.run_id,
                "status": self.state.status,
                "started_at": self.state.started_at.isoformat() if self.state.started_at else None,
                "completed_at": self.state.completed_at.isoformat() if self.state.completed_at else None,
                "report_path": self.state.report_path,
                "dashboard_path": self.state.dashboard_path,
                "report_exists": bool(self.state.report_path and Path(self.state.report_path).exists()),
            }
        if current_run and not any(item["run_id"] == current_run["run_id"] for item in runs):
            runs.insert(0, current_run)
        return runs[:limit]
