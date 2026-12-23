from __future__ import annotations

import os
import asyncio
import json
import importlib.util
import re
import sqlite3
import uuid
from contextlib import closing

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from src.config import (
    APP_VERSION,
    DATABASE_PATH,
    DATA_DIR,
    PROCESSED_DATA_DIR,
    PROJECT_ROOT,
    get_runtime_model_info,
    load_pipeline_settings,
    validate_runtime_environment,
)
from src.init_db import init_db
from src.memory import list_run_history_records
from src.api import create_knowledge_router, create_runs_router, create_settings_router
from src.api.security import SlidingWindowRateLimiter, sanitize_error_detail
from src.core.pipeline import CorePipelineService
from src.core.pdf_report import build_executive_pdf
from src.core.repository import DatabaseTool
from src.core.schemas import HealthPayload, PipelineRunRequest, PipelineRunResponse
from src.core.utils.redaction import redact_sensitive_text, sanitize_structured_payload
from src.core.utils.string_cleaner import clean_display_text
from src.rag.bm25 import BM25OkapiIndex
from src.vector_db import get_vector_collection_counts


SETTINGS = load_pipeline_settings()
REPOSITORY = DatabaseTool()
PIPELINE = CorePipelineService(repository=REPOSITORY)


def _ensure_database_ready() -> None:
    if not DATABASE_PATH.exists():
        init_db(str(DATABASE_PATH))


_ensure_database_ready()

app = FastAPI(title="AI Marketing Intelligence Platform")

FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"
_DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
_raw_cors = os.getenv("CORS_ALLOW_ORIGINS") or os.getenv("ALLOWED_ORIGINS") or ",".join(_DEFAULT_CORS_ORIGINS)
cors_origins = [
    origin.strip()
    for origin in _raw_cors.split(",")
    if origin.strip() and origin.strip() != "*"
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or _DEFAULT_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "OPTIONS"],
    allow_headers=["*"],
)

RATE_LIMITER = SlidingWindowRateLimiter()
_RATE_LIMITED_PATHS: dict[tuple[str, str], str] = {
    ("POST", "/api/run-pipeline"): "run_pipeline",
    ("POST", "/api/knowledge/upload"): "knowledge_upload",
    ("POST", "/api/knowledge/reindex"): "knowledge_reindex",
}


_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@app.middleware("http")
async def request_id_and_rate_limit_middleware(request: Request, call_next):
    incoming_req_id = (request.headers.get("X-Request-ID") or "").strip()
    req_id = incoming_req_id if _SAFE_REQ_ID_RE.match(incoming_req_id) else uuid.uuid4().hex[:16]
    request.state.request_id = req_id

    bucket = _RATE_LIMITED_PATHS.get((request.method.upper(), request.url.path))
    if bucket is not None:
        client_ip = request.client.host if request.client else "unknown"
        allowed, retry_after = RATE_LIMITER.check(client_ip, bucket)
        if not allowed:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after), "X-Request-ID": req_id},
                content={
                    "detail": "Rate limit exceeded. Please retry later.",
                    "error_code": "RATE_LIMIT_EXCEEDED",
                    "retry_after_seconds": retry_after,
                    "request_id": req_id,
                },
            )
    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    req_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=exc.status_code,
        headers={"X-Request-ID": req_id} if req_id else None,
        content={
            "detail": sanitize_error_detail(str(exc.detail)),
            "error_code": f"HTTP_{exc.status_code}",
            "request_id": req_id,
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    req_id = getattr(request.state, "request_id", None)
    _ = sanitize_error_detail(str(exc))
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error.",
            "error_code": "INTERNAL_ERROR",
            "request_id": req_id,
        },
    )

app.include_router(create_knowledge_router(pipeline_getter=lambda: PIPELINE, data_dir_getter=lambda: DATA_DIR))
app.include_router(create_runs_router(pipeline_getter=lambda: PIPELINE, repository_getter=lambda: REPOSITORY))
app.include_router(create_settings_router(pipeline_getter=lambda: PIPELINE))


@app.get("/")
async def root(request: Request) -> Any:
    serve_dist = os.getenv("SERVE_FRONTEND_DIST", "true").lower() in {"1", "true", "yes", "on"}
    accept = (request.headers.get("accept") or "").lower()
    index_file = FRONTEND_DIST_DIR / "index.html"
    if serve_dist and "text/html" in accept and index_file.is_file():
        return FileResponse(index_file)
    return {
        "name": "AI Marketing Intelligence Platform",
        "product": "AI Marketing Intelligence Platform",
        "version": APP_VERSION,
        "status": "online",
        "docs_hint": "Use the /api/* endpoints from the dashboard.",
    }


def _runtime_readiness() -> dict[str, Any]:
    settings = PIPELINE.settings
    gateway = PIPELINE.retrieval_gateway
    rag_enabled = gateway.is_rag_v2_enabled()
    database_exists = REPOSITORY.database_exists()
    schema_errors = REPOSITORY.validate_schema()
    runtime = validate_runtime_environment(
        settings=settings,
        data_dir=DATA_DIR,
        database_path=REPOSITORY.db_path,
        mock_mode=PIPELINE.router.mock_mode,
        rag_v2_enabled=rag_enabled,
    )
    errors = list(dict.fromkeys([*schema_errors, *runtime["errors"]]))
    warnings = list(runtime["warnings"])

    lifecycle, chroma, bm25, collection = gateway.storage_paths(DATA_DIR)
    vector_names = tuple(dict.fromkeys(("brand_knowledge", "good_reports", collection)))
    check_vector = rag_enabled or os.getenv("ENABLE_VECTOR_HEALTHCHECK", "false").lower() in {"1", "true", "yes", "on"}
    vector_counts = (
        get_vector_collection_counts(str(chroma), collection_names=vector_names)
        if check_vector else dict.fromkeys(vector_names)
    )
    dense_ready = bool(vector_counts[collection])
    bm25_ready = False
    lifecycle_ready = False
    mode = settings["retrieval"]["retrieval_mode"]
    if rag_enabled:
        if lifecycle.is_file():
            try:
                with closing(sqlite3.connect(f"{lifecycle.resolve().as_uri()}?mode=ro", uri=True, timeout=1)) as conn:
                    conn.execute("SELECT published_version FROM knowledge_sources LIMIT 1").fetchone()
                lifecycle_ready = True
            except (OSError, sqlite3.Error):
                pass
        if mode != "dense" and bm25.is_file():
            try:
                bm25_ready = BM25OkapiIndex.load(bm25).count() > 0
            except (OSError, ValueError, TypeError, KeyError):
                pass
        if not lifecycle_ready:
            errors.append("RAG v2 lifecycle database is missing or unreadable.")
        if mode == "hybrid" and settings["retrieval"].get("allow_partial_degradation", True):
            if not (dense_ready or bm25_ready):
                errors.append("RAG v2 hybrid search requires a populated dense or BM25 index.")
            elif not (dense_ready and bm25_ready):
                warnings.append("RAG v2 hybrid search has only one available index.")
        else:
            if mode in {"dense", "hybrid"} and not dense_ready:
                errors.append("RAG v2 dense collection is missing or empty.")
            if mode in {"bm25", "hybrid"} and not bm25_ready:
                errors.append("RAG v2 BM25 index is missing, empty or unreadable.")
    elif check_vector and not vector_counts["brand_knowledge"]:
        warnings.append("Legacy Chroma collection is missing or empty. SQL can still run.")

    frontend_ready = (FRONTEND_DIST_DIR / "index.html").is_file()
    if not frontend_ready and os.getenv("REQUIRE_FRONTEND_DIST", "false").lower() in {"1", "true", "yes", "on"}:
        errors.append("Frontend build is required but frontend/dist/index.html is missing.")
    return {
        "database_ok": database_exists and not schema_errors,
        "schema_valid": not schema_errors,
        "database_exists": database_exists,
        "memory_db_exists": Path(PIPELINE.memory_db_path or DATA_DIR / "memory.db").is_file(),
        "frontend_dist_ready": frontend_ready,
        "runtime": runtime,
        "vector_counts": vector_counts,
        "retrieval": {
            "rag_v2_enabled": rag_enabled,
            "collection_name": collection,
            "brand_knowledge": vector_counts["brand_knowledge"],
            "marketing_knowledge_v2": vector_counts[collection],
            "bm25_index_exists": bm25.is_file(),
            "lifecycle_db_exists": lifecycle.is_file(),
            "dense_index_ready": dense_ready,
            "bm25_index_ready": bm25_ready,
            "lifecycle_db_ready": lifecycle_ready,
        },
        "warnings": warnings,
        "errors": errors,
    }


@app.get("/api/health")
def get_health() -> JSONResponse:
    readiness = _runtime_readiness()
    runtime = get_runtime_model_info(settings=PIPELINE.settings)
    reports = REPOSITORY.list_reports()
    payload = {
        "status": "degraded" if readiness["errors"] else "healthy",
        "version": APP_VERSION,
        "mode": readiness["runtime"]["mode"],
        "database_ok": readiness["database_ok"],
        "database_exists": readiness["database_exists"],
        "processed_reports": len(reports),
        "latest_report": reports[0]["filename"] if reports else None,
        "pipeline_status": PIPELINE.get_status().status,
        "llm_credentials_available": {
            "primary": runtime["primary_model"]["api_connected"],
            "backup": runtime["backup_provider"]["api_connected"],
        },
        "mock_mode": PIPELINE.router.mock_mode,
        "checks": {
            "database_exists": readiness["database_exists"],
            "schema_valid": readiness["schema_valid"],
            "memory_db_exists": readiness["memory_db_exists"],
        },
        "dependencies": {
            "tabulate_installed": importlib.util.find_spec("tabulate") is not None,
            "sentence_transformers_installed": importlib.util.find_spec("sentence_transformers") is not None,
        },
        "sqlite": REPOSITORY.storage_status(),
        "vector_db": readiness["vector_counts"],
        "retrieval": readiness["retrieval"],
        "frontend_dist_ready": readiness["frontend_dist_ready"],
        "runtime_validation": readiness["runtime"],
        "warnings": readiness["warnings"],
        "errors": readiness["errors"],
    }
    return JSONResponse(status_code=200, content=payload)


@app.get("/api/ready")
def get_readiness() -> JSONResponse:
    readiness = _runtime_readiness()
    ready = not readiness["errors"]
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "version": APP_VERSION,
            "mode": readiness["runtime"]["mode"],
            "database_ok": readiness["database_ok"],
            "databases": {
                "marketing_db_exists": readiness["database_exists"],
                "memory_db_exists": readiness["memory_db_exists"],
                "schema_valid": readiness["schema_valid"],
            },
            "retrieval": readiness["retrieval"],
            "frontend_dist_ready": readiness["frontend_dist_ready"],
            "warnings": readiness["warnings"],
            "errors": readiness["errors"],
        },
    )


@app.post("/api/run-pipeline")
async def run_pipeline(request: PipelineRunRequest, http_request: Request) -> JSONResponse:
    state = PIPELINE.get_status()
    if state.status == "RUNNING" and not request.force:
        raise HTTPException(status_code=409, detail="Pipeline is already running.")

    try:
        import inspect

        sig = inspect.signature(PIPELINE.run_pipeline_async)
        params = sig.parameters
        has_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        call_kwargs: dict[str, Any] = {"user_query": request.user_query}
        if has_kwargs or "analysis_mode" in params:
            call_kwargs["analysis_mode"] = request.analysis_mode
        if has_kwargs or "data_source" in params:
            call_kwargs["data_source"] = request.data_source
        if has_kwargs or "request_id" in params:
            call_kwargs["request_id"] = getattr(http_request.state, "request_id", None)
        response = PIPELINE.run_pipeline_async(**call_kwargs)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    payload = PipelineRunResponse(
        run_id=response["run_id"],
        status=response["status"],
        message="Pipeline queued successfully.",
    )
    return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))


@app.post("/run")
async def legacy_run_pipeline(http_request: Request) -> JSONResponse:
    return await run_pipeline(PipelineRunRequest(), http_request)


@app.get("/api/pipeline-status")
async def pipeline_status() -> dict:
    return PIPELINE.get_status().model_dump(mode="json")


@app.get("/api/agent-logs")
async def agent_logs(run_id: str | None = None) -> dict[str, list[dict]]:
    return {"logs": PIPELINE.get_agent_logs(run_id=run_id)}


@app.get("/api/dashboard-data")
async def dashboard_data(run_id: str | None = None) -> dict:
    return PIPELINE.get_dashboard_data(run_id=run_id)


def _build_run_query_map() -> dict[str, str]:
    try:
        rows = list_run_history_records(limit=200, db_path=PIPELINE.memory_db_path)
    except Exception:
        return {}
    mapping: dict[str, str] = {}
    for row in rows:
        rid = str(row.get("run_id") or "").strip()
        text = str(row.get("user_query") or row.get("market_topic") or "").strip()
        if rid and text and rid not in mapping:
            mapping[rid] = text
    return mapping


def _enrich_report_record(record: dict[str, Any], query_by_run: dict[str, str]) -> dict[str, Any]:
    run_id = str(record.get("run_id") or "").strip()
    query_text = query_by_run.get(run_id, "")
    if not query_text and run_id:
        dash = REPOSITORY.load_dashboard_artifact(run_id)
        if isinstance(dash, dict):
            route_trace = dash.get("route_trace") or {}
            query_text = str(route_trace.get("user_query") or "").strip()
    if query_text:
        return {**record, "user_query": query_text, "title": query_text}
    return record


@app.get("/api/reports")
async def list_reports() -> dict[str, list[dict]]:
    query_by_run = _build_run_query_map()
    enriched = [_enrich_report_record(record, query_by_run) for record in REPOSITORY.list_reports()]
    return {"reports": enriched}


def _validate_safe_report_id(report_id: str) -> str:
    rid = str(report_id or "").strip()
    if not rid or ".." in rid or "/" in rid or "\\" in rid or "\x00" in rid:
        raise HTTPException(status_code=400, detail="Invalid report_id.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,160}", rid):
        raise HTTPException(status_code=400, detail="Invalid report_id.")
    return rid


@app.get("/api/report/{report_id}")
async def get_report(report_id: str) -> dict:
    safe_id = _validate_safe_report_id(report_id)
    report = REPOSITORY.get_report(safe_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    return _enrich_report_record(report, _build_run_query_map())


@app.get("/api/report/{report_id}/pdf")
async def export_report_pdf(report_id: str) -> Response:
    safe_id = _validate_safe_report_id(report_id)
    report = REPOSITORY.get_report(safe_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    enriched = _enrich_report_record(report, _build_run_query_map())
    run_id = str(enriched.get("run_id") or "")
    dashboard = REPOSITORY.load_dashboard_artifact(run_id) if run_id else None
    if dashboard is None:
        dashboard = PIPELINE.get_dashboard_data(run_id=run_id or None)
    pdf_bytes = build_executive_pdf(
        report_record=enriched,
        dashboard_data=dashboard,
        repository=REPOSITORY,
        pipeline=PIPELINE,
    )
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(enriched.get("id") or "report")).strip("-") or "report"
    filename = f"bao-cao-{safe_slug[:48]}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/model-info")
async def get_model_info() -> dict:
    runtime = get_runtime_model_info(settings=PIPELINE.settings)
    runtime["router"] = {
        "selected_mode": os.getenv("MODEL_PROVIDER", "auto"),
        "mock_mode": PIPELINE.router.mock_mode,
        "nvidia_rpm_limit": int(os.getenv("NVIDIA_RPM_LIMIT", "40")),
    }
    return runtime


@app.get("/api/run-history")
async def run_history(limit: int = 20) -> dict[str, list[dict]]:
    safe_limit = min(max(limit, 1), 100)
    return {"runs": PIPELINE.get_run_history(limit=safe_limit)}


_FORBIDDEN_SSE_KEYS = frozenset(
    {
        "system_prompt",
        "user_prompt",
        "raw_prompt",
        "prompt_template",
        "api_key",
        "secret",
        "token",
        "password",
        "authorization",
        "bearer",
    }
)


def _sanitize_sse_payload(payload: Any) -> Any:
    """Strip internal prompt fields and redact secrets/credentials before SSE emission."""
    if isinstance(payload, dict):
        cleaned: dict[str, Any] = {}
        for k, v in payload.items():
            if str(k).strip().lower() in _FORBIDDEN_SSE_KEYS:
                continue
            if k in {"message", "summary", "response_markdown", "report_markdown", "markdown"} and isinstance(v, str):
                v = clean_display_text(v)
            cleaned[k] = _sanitize_sse_payload(v)
        return sanitize_structured_payload(cleaned)
    if isinstance(payload, list):
        return [_sanitize_sse_payload(item) for item in payload]
    if isinstance(payload, str):
        return redact_sensitive_text(payload)
    return payload


def _sse_frame(payload: dict) -> str:
    safe_payload = _sanitize_sse_payload(payload)
    return f"data: {json.dumps(safe_payload, ensure_ascii=False)}\n\n"


@app.get("/api/stream/pipeline-status")
async def stream_pipeline_status(run_id: str | None = None) -> StreamingResponse:
    async def event_stream():
        last_payload = None
        try:
            while True:
                payload = PIPELINE.get_status().model_dump(mode="json")
                serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
                is_terminal = payload.get("status") in {"COMPLETED", "FAILED"} and (
                    not run_id or payload.get("run_id") == run_id
                )
                if serialized != last_payload or is_terminal:
                    yield _sse_frame(payload)
                    last_payload = serialized
                if is_terminal:
                    break
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            return

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/stream/agent-logs")
async def stream_agent_logs(run_id: str | None = None) -> StreamingResponse:
    async def event_stream():
        last_payload = None
        try:
            while True:
                payload = {"logs": PIPELINE.get_agent_logs(run_id=run_id)}
                serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
                if serialized != last_payload:
                    yield _sse_frame(payload)
                    last_payload = serialized
                state = PIPELINE.get_status().model_dump(mode="json")
                if run_id and state.get("run_id") == run_id and state.get("status") in {"COMPLETED", "FAILED"}:
                    break
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            return

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/pipeline-logs")
async def legacy_pipeline_logs(run_id: str | None = None) -> dict[str, list[dict]]:
    return {"logs": PIPELINE.get_agent_logs(run_id=run_id)}


@app.get("/api/social-posts")
async def legacy_social_posts() -> dict:
    dashboard = PIPELINE.get_dashboard_data()
    return {"posts": dashboard.get("insights", [])}


@app.get("/api/kpi-summary")
async def legacy_kpi_summary() -> dict:
    dashboard = PIPELINE.get_dashboard_data()
    return {"kpi_cards": dashboard.get("kpi_cards", [])}


@app.get("/{full_path:path}")
async def serve_spa_static(full_path: str) -> Any:
    if full_path.startswith(("api/", "docs", "redoc", "openapi.json")) or full_path in {"api", "run"}:
        raise HTTPException(status_code=404, detail="Not found.")
    serve_dist = os.getenv("SERVE_FRONTEND_DIST", "true").lower() in {"1", "true", "yes", "on"}
    if serve_dist and FRONTEND_DIST_DIR.is_dir():
        root_resolved = FRONTEND_DIST_DIR.resolve()
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        if candidate.is_relative_to(root_resolved) and candidate.is_file():
            return FileResponse(candidate)
        index_file = root_resolved / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="Not found.")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)

