from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.config import get_runtime_model_info


class SettingsUpdateRequest(BaseModel):
    mock_mode: bool | None = None
    rag_v2_enabled: bool | None = None
    retrieval_mode: Literal["hybrid", "dense", "bm25"] | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    default_language: Literal["vi", "en"] | None = None
    market_topic: str | None = Field(default=None, min_length=2, max_length=200)


def create_settings_router(
    *,
    pipeline_getter: Callable[[], Any],
) -> APIRouter:
    router = APIRouter(prefix="/api/settings", tags=["settings"])

    def _build_safe_settings() -> dict[str, Any]:
        pipeline = pipeline_getter()
        settings = pipeline.settings or {}
        ret_cfg = settings.get("retrieval") or {}
        pipe_cfg = settings.get("pipeline") or {}
        runtime = get_runtime_model_info(settings=settings)
        return {
            "mock_mode": pipeline.router.mock_mode,
            "rag_v2_enabled": pipeline.retrieval_gateway.is_rag_v2_enabled(),
            "retrieval_mode": str(ret_cfg.get("retrieval_mode") or "hybrid"),
            "top_k": int(ret_cfg.get("final_top_k") or 5),
            "default_language": str(pipe_cfg.get("default_language") or "vi"),
            "market_topic": str(pipe_cfg.get("market_topic") or ""),
            "providers": {
                "primary": {
                    "name": runtime["primary_model"]["name"],
                    "provider": runtime["primary_model"].get("provider") or "NVIDIA NIM",
                    "api_key_configured": bool(runtime["primary_model"]["api_connected"]),
                },
                "backup": {
                    "name": runtime["backup_provider"]["name"],
                    "provider": runtime["backup_provider"].get("provider") or "OpenRouter",
                    "api_key_configured": bool(runtime["backup_provider"]["api_connected"]),
                },
            },
        }

    @router.get("")
    async def get_settings() -> dict[str, Any]:
        return _build_safe_settings()

    @router.put("")
    async def update_settings(body: SettingsUpdateRequest) -> dict[str, Any]:
        pipeline = pipeline_getter()
        changes = body.model_dump(exclude_none=True)
        if body.market_topic is not None:
            changes["market_topic"] = body.market_topic.strip()
            if len(changes["market_topic"]) < 2:
                raise HTTPException(status_code=422, detail="Market topic must contain at least two non-padding characters.")
        if changes:
            try:
                pipeline.update_runtime_settings(changes)
            except RuntimeError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

        return _build_safe_settings()

    return router
