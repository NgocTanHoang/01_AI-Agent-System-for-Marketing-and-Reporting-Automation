from __future__ import annotations

import os
from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.config import get_runtime_model_info
from src.core.llm.routing import resolve_provider_api_keys


class SettingsUpdateRequest(BaseModel):
    mock_mode: bool | None = None
    rag_v2_enabled: bool | None = None
    retrieval_mode: Literal["hybrid", "dense", "bm25"] | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    default_language: Literal["vi", "en"] | None = None
    market_topic: str | None = Field(default=None, min_length=2, max_length=200)


def _extract_clean_model(raw_name: str | None) -> str:
    text = str(raw_name or "").strip()
    for suffix in (" via NVIDIA NIM", " via OpenRouter"):
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
    return text or "N/A"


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
        llm_cfg = settings.get("llm") or {}
        primary_cfg = llm_cfg.get("primary") or {}
        backup_cfg = llm_cfg.get("backup") or {}
        runtime = get_runtime_model_info(settings=settings)
        primary_provider = runtime["primary_model"].get("provider") or primary_cfg.get("provider") or "NVIDIA NIM"
        backup_provider = runtime["backup_provider"].get("name") or backup_cfg.get("provider") or "OpenRouter"
        primary_model = _extract_clean_model(runtime["primary_model"].get("name"))
        backup_configured = bool(runtime["backup_provider"]["api_connected"])
        raw_backup_model = backup_cfg.get("model_id") if backup_configured else None
        backup_model = _extract_clean_model(str(raw_backup_model)) if raw_backup_model else None
        if backup_model == "N/A":
            backup_model = None

        api_keys = resolve_provider_api_keys()
        fallbacks: list[dict[str, Any]] = []
        seen_fb: set[tuple[str, str | None]] = set()

        def _append_fallback(provider_label: str, model_val: str | None, configured_flag: bool) -> None:
            clean_model = _extract_clean_model(model_val) if model_val else None
            if clean_model == "N/A":
                clean_model = None
            sig = (provider_label, clean_model)
            if sig in seen_fb:
                return
            seen_fb.add(sig)
            fallbacks.append(
                {
                    "provider": provider_label,
                    "model": clean_model if configured_flag else None,
                    "api_key_configured": configured_flag,
                }
            )

        if backup_configured:
            _append_fallback(backup_provider, backup_model or os.getenv("OPENROUTER_MODEL_PRIMARY"), True)
        for fb in (llm_cfg.get("fallbacks") or llm_cfg.get("fallback_models") or []):
            if isinstance(fb, dict):
                fb_prov = str(fb.get("provider") or primary_provider)
                lower_prov = fb_prov.lower()
                is_cfg = (
                    bool(api_keys.get("openrouter")) if "openrouter" in lower_prov
                    else bool(api_keys.get("groq")) if "groq" in lower_prov
                    else bool(api_keys.get("cerebras")) if "cerebras" in lower_prov
                    else bool(api_keys.get("nvidia"))
                )
                _append_fallback(fb_prov, str(fb.get("model_id") or fb.get("name") or ""), is_cfg)
        if api_keys.get("groq"):
            _append_fallback("Groq", os.getenv("GROQ_MODEL") or "qwen/qwen3-32b", True)
        if api_keys.get("cerebras"):
            _append_fallback("Cerebras", os.getenv("CEREBRAS_MODEL") or None, True)

        default_lang = str(pipe_cfg.get("default_language") or "vi")
        raw_topic = str(pipe_cfg.get("market_topic") or "")
        if default_lang == "vi" and raw_topic.strip() == "Smartphone marketing campaigns in Vietnam":
            raw_topic = "Chiến dịch marketing smartphone tại Việt Nam"

        last_run_model = None
        try:
            dash = pipeline.get_dashboard_data() or {}
            agents = dash.get("agent_status") or []
            for ag in reversed(agents):
                if isinstance(ag, dict) and ag.get("status") == "completed" and ag.get("model"):
                    last_run_model = _extract_clean_model(str(ag["model"]))
                    break
        except Exception:
            last_run_model = None
        return {
            "mock_mode": pipeline.router.mock_mode,
            "rag_v2_enabled": pipeline.retrieval_gateway.is_rag_v2_enabled(),
            "retrieval_mode": str(ret_cfg.get("retrieval_mode") or "hybrid"),
            "top_k": int(ret_cfg.get("final_top_k") or 5),
            "default_language": default_lang,
            "market_topic": raw_topic,
            "last_run_model": last_run_model,
            "providers": {
                "primary": {
                    "name": runtime["primary_model"]["name"],
                    "provider": primary_provider,
                    "model": primary_model,
                    "api_key_configured": bool(runtime["primary_model"]["api_connected"]),
                },
                "backup": {
                    "name": backup_model or backup_provider,
                    "provider": backup_provider,
                    "model": backup_model,
                    "api_key_configured": backup_configured,
                },
                "fallbacks": fallbacks,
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
