from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from src.memory import list_run_history_records, set_run_pinned


_SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _validate_safe_run_id(run_id: str) -> str:
    rid = str(run_id or "").strip()
    if not rid or ".." in rid or "/" in rid or "\\" in rid or "\x00" in rid or not _SAFE_RUN_ID_RE.fullmatch(rid):
        raise HTTPException(status_code=400, detail="Invalid run_id.")
    return rid


class PinRunRequest(BaseModel):
    pinned: bool


def create_runs_router(
    *,
    pipeline_getter: Callable[[], Any],
    repository_getter: Callable[[], Any],
) -> APIRouter:
    router = APIRouter(prefix="/api/runs", tags=["runs"])

    @router.get("")
    async def list_runs(
        q: str = Query(default=""),
        status: str | None = Query(default=None),
        pinned: bool | None = Query(default=None),
        limit: int = Query(default=25, ge=1, le=100),
    ) -> dict[str, Any]:
        pipeline = pipeline_getter()
        repo = repository_getter()
        mem_rows = list_run_history_records(
            limit=limit,
            q=q or None,
            status=status or None,
            pinned=pinned,
            db_path=pipeline.memory_db_path,
        )
        mem_by_id = {r["run_id"]: r for r in mem_rows}

        # Merge with repository artifacts so runs created outside memory.db also surface cleanly
        if pinned is None:
            for item in repo.list_runs(limit=limit):
                rid = item.get("run_id")
                if not rid or rid in mem_by_id:
                    continue
                if status and str(item.get("status", "")).upper() != status.strip().upper():
                    continue
                if q and q.strip().lower() not in f"{rid} {item.get('report_path', '')}".lower():
                    continue
                mem_by_id[rid] = {
                    "run_id": rid,
                    "market_topic": "",
                    "user_query": "",
                    "report_filename": Path(item["report_path"]).name if item.get("report_path") else "",
                    "status": str(item.get("status", "COMPLETED")).upper(),
                    "pinned": False,
                    "timestamp": item.get("completed_at") or item.get("started_at"),
                }

        runs_list = list(mem_by_id.values())
        runs_list.sort(key=lambda r: (1 if r.get("pinned") else 0, str(r.get("timestamp") or "")), reverse=True)
        return {"runs": runs_list[:limit], "total": len(runs_list)}

    @router.get("/{run_id}")
    async def get_run_detail(run_id: str) -> dict[str, Any]:
        run_id = _validate_safe_run_id(run_id)
        pipeline = pipeline_getter()
        repo = repository_getter()
        dashboard_data = repo.load_dashboard_artifact(run_id)
        agent_logs = repo.load_agent_logs(run_id)
        report_payload = repo.get_report(run_id)

        mem_rows = list_run_history_records(limit=5, q=run_id, db_path=pipeline.memory_db_path)
        mem_match = next((r for r in mem_rows if r["run_id"] == run_id), None)

        if dashboard_data is None and report_payload is None and mem_match is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

        dash = dashboard_data or {}
        return {
            "run_id": run_id,
            "status": (dash.get("last_run") or {}).get("status") or (mem_match or {}).get("status") or "COMPLETED",
            "pinned": bool((mem_match or {}).get("pinned", False)),
            "user_query": (dash.get("route_trace") or {}).get("user_query") or (mem_match or {}).get("user_query") or "",
            "dashboard_data": dash,
            "citations": dash.get("citations", []),
            "abstention": dash.get("abstention"),
            "retrieval_trace": dash.get("retrieval_trace"),
            "agent_logs": agent_logs,
            "response_markdown": dash.get("response_markdown") or "",
            "report_markdown": (report_payload or {}).get("content") or dash.get("report_markdown") or "",
            "artifact": dash.get("artifact"),
        }

    @router.patch("/{run_id}/pin")
    async def pin_run(run_id: str, body: PinRunRequest) -> dict[str, Any]:
        run_id = _validate_safe_run_id(run_id)
        pipeline = pipeline_getter()
        set_run_pinned(run_id, body.pinned, db_path=pipeline.memory_db_path)
        return {"run_id": run_id, "pinned": body.pinned}

    return router
