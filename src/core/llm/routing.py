from __future__ import annotations

import os
from dataclasses import dataclass

from src.config import load_pipeline_settings
from src.core.llm.providers import TaskType


@dataclass(frozen=True)
class ProviderTarget:
    provider_name: str
    model_id: str
    api_key: str | None
    base_url: str
    rpm_limit: int | None = None
    key_env: str = ""


MODEL_TIER_MAPPING: dict[str, str] = {
    "Creative Researcher Agent": "creative",
    "Marketing Router Agent": "classification",
    "Query Relaxation Helper": "classification",
    "Marketing SQL Planner": "coding",
    "Insight Synthesizer Agent": "summarization",
    "Artifact Composer Agent": "summarization",
}

MODEL_TIERS: dict[str, dict] = {
    "analytical": {
        "provider_name": "nvidia-nim",
        "model_id": "openai/gpt-oss-20b",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "key_env": "NVIDIA_API_KEY",
        "rpm_limit": 40,
    },
    "creative": {
        "provider_name": "groq",
        "model_id": "qwen/qwen3-32b",
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "rpm_limit": 60,
    },
    "fallback": {
        "provider_name": "nvidia-nim-fallback",
        "model_id": "openai/gpt-oss-20b",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "key_env": "NVIDIA_API_KEY",
        "rpm_limit": 40,
    },
    "openrouter_fallback": {
        "provider_name": "openrouter",
        "model_id": "openai/gpt-oss-120b:free",
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "rpm_limit": 60,
    },
}


def resolve_provider_api_keys() -> dict[str, str | None]:
    return {
        "nvidia": os.getenv("NVIDIA_API_KEY") or os.getenv("NVIDIA_NIM_API_KEY"),
        "groq": os.getenv("GROQ_API_KEY"),
        "openrouter": os.getenv("OPENROUTER_API_KEY"),
        "cerebras": os.getenv("CEREBRAS_API_KEY"),
    }


def _key_for_provider(provider_name: str, api_keys: dict[str, str | None]) -> str | None:
    lower = provider_name.lower()
    if "nvidia" in lower:
        return api_keys.get("nvidia")
    if "groq" in lower:
        return api_keys.get("groq")
    if "openrouter" in lower:
        return api_keys.get("openrouter")
    if "cerebras" in lower:
        return api_keys.get("cerebras")
    return None


def _split_csv_env(var_name: str) -> list[str]:
    raw = os.getenv(var_name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def _expand_env_provider_chain(api_keys: dict[str, str | None]) -> list[dict]:
    chain_entries = _split_csv_env("LLM_PROVIDER_CHAIN")
    if not chain_entries:
        return []

    nvidia_rpm = int(os.getenv("NVIDIA_RPM_LIMIT", "40"))
    openrouter_rpm = int(os.getenv("OPENROUTER_RPM_LIMIT", "60"))
    raw_chain: list[dict] = []

    for token in chain_entries:
        key = token.lower()
        if key == "openrouter":
            mid = os.getenv("OPENROUTER_MODEL_PRIMARY") or os.getenv("OPENROUTER_MODEL_ID") or "google/gemma-4-26b-a4b-it:free"
            raw_chain.append(
                {
                    "provider_name": "openrouter",
                    "model_id": mid,
                    "base_url": "https://openrouter.ai/api/v1",
                    "key_env": "OPENROUTER_API_KEY",
                    "rpm_limit": openrouter_rpm,
                }
            )
        elif key == "openrouter_secondary":
            mid = os.getenv("OPENROUTER_MODEL_SECONDARY") or os.getenv("OPENROUTER_FALLBACK_MODEL_ID") or "google/gemma-4-31b-it:free"
            raw_chain.append(
                {
                    "provider_name": "openrouter",
                    "model_id": mid,
                    "base_url": "https://openrouter.ai/api/v1",
                    "key_env": "OPENROUTER_API_KEY",
                    "rpm_limit": openrouter_rpm,
                }
            )
        elif key == "cerebras":
            base = os.getenv("CEREBRAS_BASE_URL", "https://api.cerebras.ai/v1")
            models = [os.getenv("CEREBRAS_MODEL", "").strip(), *_split_csv_env("CEREBRAS_FALLBACK_MODELS")]
            for mid in [m for m in models if m]:
                raw_chain.append(
                    {
                        "provider_name": "cerebras",
                        "model_id": mid,
                        "base_url": base,
                        "key_env": "CEREBRAS_API_KEY",
                        "rpm_limit": 60,
                    }
                )
        elif key == "groq":
            base = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
            models = [os.getenv("GROQ_MODEL", "").strip(), *_split_csv_env("GROQ_FALLBACK_MODELS"), "qwen/qwen3-32b"]
            for mid in [m for m in models if m]:
                raw_chain.append(
                    {
                        "provider_name": "groq",
                        "model_id": mid,
                        "base_url": base,
                        "key_env": "GROQ_API_KEY",
                        "rpm_limit": 60,
                    }
                )
        elif key == "nvidia":
            base = os.getenv("NVIDIA_NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")
            models = [os.getenv("NVIDIA_NIM_MODEL", "").strip(), *_split_csv_env("NVIDIA_NIM_FALLBACK_MODELS")]
            for mid in [m for m in models if m]:
                raw_chain.append(
                    {
                        "provider_name": "nvidia-nim",
                        "model_id": mid,
                        "base_url": base,
                        "key_env": "NVIDIA_API_KEY",
                        "rpm_limit": nvidia_rpm,
                    }
                )
    return raw_chain


def resolve_task_chain(agent_name: str, task_type: TaskType | None = None) -> list[ProviderTarget]:
    """Resolve ordered provider targets for an agent/task from config + env overrides."""
    settings = load_pipeline_settings()
    llm_cfg = settings.get("llm", {})
    configured_tasks = llm_cfg.get("tasks", {})
    api_keys = resolve_provider_api_keys()

    effective_task = task_type or MODEL_TIER_MAPPING.get(agent_name, "analytical")
    nvidia_rpm = int(os.getenv("NVIDIA_RPM_LIMIT", "40"))
    openrouter_rpm = int(os.getenv("OPENROUTER_RPM_LIMIT", "60"))
    openrouter_model = os.getenv("OPENROUTER_FALLBACK_MODEL_ID", "openai/gpt-oss-120b:free")

    raw_chain: list[dict] = _expand_env_provider_chain(api_keys)
    if not raw_chain:
        if effective_task in configured_tasks:
            task_cfg = configured_tasks[effective_task]
            if isinstance(task_cfg, dict) and task_cfg.get("provider") != "mock":
                raw_chain.append(task_cfg)

        if effective_task == "creative":
            raw_chain.append(MODEL_TIERS["creative"])
            raw_chain.append(MODEL_TIERS["fallback"])
        else:
            raw_chain.append(MODEL_TIERS["analytical"])
            raw_chain.append(MODEL_TIERS["fallback"])

        # Always append OpenRouter fallback target
        raw_chain.append(
            {
                "provider_name": "openrouter",
                "model_id": openrouter_model,
                "base_url": "https://openrouter.ai/api/v1",
                "key_env": "OPENROUTER_API_KEY",
                "rpm_limit": openrouter_rpm,
            }
        )

    seen: set[tuple[str, str]] = set()
    targets: list[ProviderTarget] = []
    for item in raw_chain:
        pname = item.get("provider_name") or item.get("provider") or "nvidia-nim"
        mid = item.get("model_id", "openai/gpt-oss-20b")
        if pname == "groq" and mid == "qwen-2.5-32b-instruct":
            mid = "qwen/qwen3-32b"
        base_url = item.get("base_url") or (
            "https://api.groq.com/openai/v1"
            if "groq" in pname
            else "https://openrouter.ai/api/v1"
            if "openrouter" in pname
            else "https://integrate.api.nvidia.com/v1"
        )
        rpm = item.get("rpm_limit") or (nvidia_rpm if "nvidia" in pname else openrouter_rpm)
        key_env = item.get("key_env") or (
            "GROQ_API_KEY"
            if "groq" in pname
            else "OPENROUTER_API_KEY"
            if "openrouter" in pname
            else "NVIDIA_API_KEY"
        )
        sig = (base_url, mid)
        if sig in seen:
            continue
        seen.add(sig)
        targets.append(
            ProviderTarget(
                provider_name=pname,
                model_id=mid,
                api_key=_key_for_provider(pname, api_keys),
                base_url=base_url,
                rpm_limit=rpm,
                key_env=key_env,
            )
        )
    return targets
