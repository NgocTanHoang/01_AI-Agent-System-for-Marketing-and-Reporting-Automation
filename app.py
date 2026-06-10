from __future__ import annotations

import os
import asyncio
import json
import importlib.util

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from src.config import DATABASE_PATH, PROCESSED_DATA_DIR, get_runtime_model_info, load_pipeline_settings
from src.init_db import init_db
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.core.schemas import HealthPayload, PipelineRunRequest, PipelineRunResponse
from src.vector_db import get_vector_collection_counts


SETTINGS = load_pipeline_settings()
REPOSITORY = DatabaseTool()
PIPELINE = CorePipelineService(repository=REPOSITORY)


def _ensure_database_ready() -> None:
    if not DATABASE_PATH.exists():
        init_db(str(DATABASE_PATH))


_ensure_database_ready()

app = FastAPI(title="AI Marketing Intelligence System")

cors_origins = [origin.strip() for origin in os.getenv("CORS_ALLOW_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "name": "AI Marketing Intelligence System",
        "product": "AI Marketing Intelligence System",
        "status": "online",
        "docs_hint": "Use the /api/* endpoints from the dashboard.",
    }


@app.get("/api/health")
async def get_health() -> JSONResponse:
    runtime = get_runtime_model_info(settings=SETTINGS)
    schema_errors = REPOSITORY.validate_schema()
    vector_counts = {"brand_knowledge": None, "good_reports": None}
    if os.getenv("ENABLE_VECTOR_HEALTHCHECK", "false").lower() in {"1", "true", "yes", "on"}:
        vector_counts = get_vector_collection_counts()
    sqlite_status = REPOSITORY.storage_status()
    payload = {
        "status": "healthy",
        "database_exists": DATABASE_PATH.exists(),
        "processed_reports": len(REPOSITORY.list_reports()),
        "latest_report": REPOSITORY.latest_report_name(),
        "pipeline_status": PIPELINE.get_status().status,
        "llm_credentials_available": {
            "primary": runtime["primary_model"]["api_connected"],
            "backup": runtime["backup_provider"]["api_connected"],
        },
        "mock_mode": os.getenv("ENABLE_MOCK_LLM", "true").lower() in {"1", "true", "yes", "on"},
        "checks": {
            "database_exists": DATABASE_PATH.exists(),
            "schema_valid": not schema_errors,
        },
        "dependencies": {
            "tabulate_installed": importlib.util.find_spec("tabulate") is not None,
            "sentence_transformers_installed": importlib.util.find_spec("sentence_transformers") is not None,
        },
        "sqlite": sqlite_status,
        "vector_db": vector_counts,
        "warnings": schema_errors,
    }
    return JSONResponse(status_code=200, content=payload)


@app.post("/api/run-pipeline")
async def run_pipeline(request: PipelineRunRequest) -> JSONResponse:
    state = PIPELINE.get_status()
    if state.status == "RUNNING" and not request.force:
        raise HTTPException(status_code=409, detail="Pipeline is already running.")

    response = PIPELINE.run_pipeline_async(user_query=request.user_query)
    payload = PipelineRunResponse(
        run_id=response["run_id"],
        status=response["status"],
        message="Pipeline queued successfully.",
    )
    return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))


@app.post("/run")
async def legacy_run_pipeline() -> JSONResponse:
    return await run_pipeline(PipelineRunRequest())


@app.get("/api/pipeline-status")
async def pipeline_status() -> dict:
    return PIPELINE.get_status().model_dump(mode="json")


@app.get("/api/agent-logs")
async def agent_logs(run_id: str | None = None) -> dict[str, list[dict]]:
    return {"logs": PIPELINE.get_agent_logs(run_id=run_id)}


@app.get("/api/dashboard-data")
async def dashboard_data(run_id: str | None = None) -> dict:
    return PIPELINE.get_dashboard_data(run_id=run_id)


@app.get("/api/reports")
async def list_reports() -> dict[str, list[dict]]:
    return {"reports": REPOSITORY.list_reports()}


@app.get("/api/report/{report_id}")
async def get_report(report_id: str) -> dict:
    report = REPOSITORY.get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    return report


@app.get("/api/model-info")
async def get_model_info() -> dict:
    runtime = get_runtime_model_info(settings=SETTINGS)
    runtime["router"] = {
        "selected_mode": os.getenv("MODEL_PROVIDER", "auto"),
        "mock_mode": os.getenv("ENABLE_MOCK_LLM", "true").lower() in {"1", "true", "yes", "on"},
        "nvidia_rpm_limit": int(os.getenv("NVIDIA_RPM_LIMIT", "40")),
    }
    return runtime


@app.get("/api/run-history")
async def run_history(limit: int = 20) -> dict[str, list[dict]]:
    safe_limit = min(max(limit, 1), 100)
    return {"runs": PIPELINE.get_run_history(limit=safe_limit)}


def _sse_frame(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.get("/api/stream/pipeline-status")
async def stream_pipeline_status() -> StreamingResponse:
    async def event_stream():
        last_payload = None
        while True:
            payload = PIPELINE.get_status().model_dump(mode="json")
            serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            if serialized != last_payload or payload.get("status") in {"COMPLETED", "FAILED"}:
                yield _sse_frame(payload)
                last_payload = serialized
            if payload.get("status") in {"COMPLETED", "FAILED"}:
                break
            await asyncio.sleep(2)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/stream/agent-logs")
async def stream_agent_logs(run_id: str | None = None) -> StreamingResponse:
    async def event_stream():
        last_payload = None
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


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)

