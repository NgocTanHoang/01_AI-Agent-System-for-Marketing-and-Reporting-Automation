from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.core.utils.redaction import redact_sensitive_text, sanitize_structured_payload


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class PipelineTraceRecord(BaseModel):
    timestamp: str = Field(default_factory=_utc_now_iso)
    request_id: str | None = None
    run_id: str
    trace_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])
    status: str
    user_query: str = ""
    route: str | None = None
    analysis_mode: str = "auto"
    data_source: str = "auto"
    agent_execution_trace: list[dict[str, Any]] = Field(default_factory=list)
    tool_execution_trace: list[dict[str, Any]] = Field(default_factory=list)
    retrieval_trace: dict[str, Any] | None = None
    knowledge_ids_used: list[str] = Field(default_factory=list)
    error_classification: str | None = None
    latency_ms: int = 0
    usage_metrics: dict[str, int] = Field(default_factory=lambda: {"estimated_total": 0})
    cost_estimate_usd: float = 0.0


class JSONLTraceLogger:
    """Thread-safe rotating JSONL trace logger with mandatory secret redaction."""

    def __init__(
        self,
        trace_dir: Path | str,
        *,
        filename: str = "traces.jsonl",
        max_bytes: int = 5 * 1024 * 1024,
    ) -> None:
        self.trace_dir = Path(trace_dir)
        self.filename = filename
        self.max_bytes = max(1024, int(max_bytes))
        self._lock = threading.Lock()

    @property
    def file_path(self) -> Path:
        return self.trace_dir / self.filename

    def _rotate_if_needed(self) -> None:
        target = self.file_path
        if target.exists() and target.stat().st_size >= self.max_bytes:
            rotated = self.trace_dir / f"{target.stem}.1{target.suffix}"
            os.replace(target, rotated)

    def emit(self, record: PipelineTraceRecord | dict[str, Any]) -> Path:
        payload = record.model_dump(mode="json") if isinstance(record, PipelineTraceRecord) else dict(record)
        safe_payload = sanitize_structured_payload(payload)
        line = redact_sensitive_text(json.dumps(safe_payload, ensure_ascii=False))
        with self._lock:
            self.trace_dir.mkdir(parents=True, exist_ok=True)
            self._rotate_if_needed()
            with self.file_path.open("a", encoding="utf-8") as fp:
                fp.write(line + "\n")
        return self.file_path

    def read_recent(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.file_path.exists():
            return []
        lines = self.file_path.read_text(encoding="utf-8").splitlines()
        out: list[dict[str, Any]] = []
        for raw in lines[-max(1, int(limit)) :]:
            raw = raw.strip()
            if not raw:
                continue
            try:
                out.append(json.loads(raw))
            except json.JSONDecodeError:
                continue
        return out
