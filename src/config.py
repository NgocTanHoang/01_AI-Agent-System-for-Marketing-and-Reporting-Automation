import json
import logging
import os
import sys
from copy import deepcopy
from pathlib import Path

from dotenv import load_dotenv

# --- PATH CONFIGURATION ---
SRC_DIR = Path(__file__).parent
PROJECT_ROOT = SRC_DIR.parent
CONFIG_DIR = PROJECT_ROOT / "config"

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PROJECT_ROOT / ".env.local")

DATA_DIR = PROJECT_ROOT / (os.getenv("DATA_DIR", "").strip() or "data")
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
LOGS_DIR = PROJECT_ROOT / (os.getenv("LOGS_DIR", "").strip() or "logs")

# Ensure directories exist
for directory in [CONFIG_DIR, DATA_DIR, RAW_DATA_DIR, PROCESSED_DATA_DIR, LOGS_DIR]:
    directory.mkdir(parents=True, exist_ok=True)


def _is_truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _resolve_database_path() -> Path:
    configured = (os.getenv("CORE_DATABASE_URL") or "").strip()
    if not configured:
        return RAW_DATA_DIR / "marketing_intelligence.db"
    if configured.startswith("sqlite:///"):
        return Path(configured.replace("sqlite:///", "", 1))
    if configured.startswith("sqlite://"):
        return Path(configured.replace("sqlite://", "", 1))
    return Path(configured)

# --- APP CONFIGURATION ---
APP_VERSION = "1.0.0"
DATABASE_PATH = _resolve_database_path()
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
HTTP_TIMEOUT = 30
LLM_TIMEOUT = 600
MAX_RETRIES = 3
PIPELINE_CONFIG_PATH = CONFIG_DIR / "pipeline.json"
SQLITE_BUSY_TIMEOUT_MS = int(os.getenv("SQLITE_BUSY_TIMEOUT_MS", "30000"))
SQLITE_ENABLE_WAL = _is_truthy(os.getenv("SQLITE_ENABLE_WAL", "true"))
TELEMETRY_ENABLED = _is_truthy(os.getenv("TELEMETRY_ENABLED", "true"))

OPENROUTER_MODEL_ID = os.getenv("OPENROUTER_MODEL_ID", "openai/gpt-oss-120b")
OPENROUTER_MODEL_NAME = os.getenv("OPENROUTER_MODEL_NAME", "gpt-oss-120b")
OPENROUTER_MODEL_CONTEXT_WINDOW = os.getenv("OPENROUTER_MODEL_CONTEXT_WINDOW", "131K")
OPENROUTER_FALLBACK_MODEL_ID = os.getenv("OPENROUTER_FALLBACK_MODEL_ID", "openai/gpt-oss-120b:free")
OPENROUTER_FALLBACK_MODEL_NAME = os.getenv("OPENROUTER_FALLBACK_MODEL_NAME", "gpt-oss-120b (free)")
NVIDIA_OPENAI_MODEL_ID = os.getenv("NVIDIA_OPENAI_MODEL_ID", "openai/gpt-oss-120b")
NVIDIA_OPENAI_MODEL_NAME = os.getenv("NVIDIA_OPENAI_MODEL_NAME", "gpt-oss-120b via NVIDIA NIM")

DEFAULT_PIPELINE_SETTINGS = {
    "pipeline": {
        "market_topic": "Xu hướng smartphone 2026 và thị trường AI Phone",
        "report_prefix": "Smartphone_Strategic_Report",
        "feedback_signal_limit": 5,
        "feedback_lookback_days": 30,
        "signal_recent_window_minutes": 10,
    },
    "analysis": {
        "allowed_regions": ["North", "South", "Central", "Highlands"],
        "reference_roi_data": (
            "TikTok=1383.21 (budget 235tr), Instagram=995.0 (budget 28tr), "
            "Facebook=980.42 (budget 166tr), KOL=951.66, "
            "YouTube=333.57 (budget 461tr), Google Search=332.98 (budget 468tr)"
        ),
    },
    "llm": {
        "temperature": 0.3,
        "max_tokens": 4096,
        "timeout": LLM_TIMEOUT,
        "primary": {
            "name": NVIDIA_OPENAI_MODEL_NAME,
            "provider": "NVIDIA NIM (OpenAI-compatible)",
            "model_id": NVIDIA_OPENAI_MODEL_ID,
            "parameters": "120B",
            "context_window": "128K",
            "env_keys": ["NVIDIA_NIM_API_KEY", "NVIDIA_API_KEY"],
        },
        "backup": {
            "name": OPENROUTER_MODEL_NAME,
            "provider": "OpenRouter",
            "model_id": f"openrouter/{OPENROUTER_MODEL_ID}",
            "parameters": "31B",
            "context_window": OPENROUTER_MODEL_CONTEXT_WINDOW,
            "env_keys": ["OPENROUTER_API_KEY"],
        },
        "fallbacks": [
            {
                "name": OPENROUTER_FALLBACK_MODEL_NAME,
                "provider": "OpenRouter",
                "model_id": f"openrouter/{OPENROUTER_FALLBACK_MODEL_ID}",
                "parameters": "120B",
                "context_window": "131K",
                "env_keys": ["OPENROUTER_API_KEY"],
            }
        ],
    },
    "dashboard": {
        "social_post_limit": 5,
        "orchestrator": {"name": "CrewAI", "version": "0.1"},
        "agents": [
            {"role": "Intelligence Lead", "tools": ["search_internet", "query_marketing_db"]},
            {"role": "Creative Director", "tools": ["query_marketing_db"]},
            {"role": "Brand Strategist", "tools": ["read_marketing_content"]},
            {"role": "Chief Strategy Officer (CSO)", "tools": ["query_marketing_db", "save_report", "create_sales_chart", "signal_update"]},
        ],
        "tools": [
            {"name": "search_internet", "type": "Web", "desc": "Tìm kiếm xu hướng thị trường"},
            {"name": "query_marketing_db", "type": "SQL", "desc": "Truy xuất dữ liệu read-only từ SQLite"},
            {"name": "read_marketing_content", "type": "Content", "desc": "Đọc tài liệu marketing nội bộ"},
            {"name": "save_report", "type": "Output", "desc": "Lưu báo cáo Markdown"},
            {"name": "create_sales_chart", "type": "Chart", "desc": "Vẽ biểu đồ từ dữ liệu JSON"},
            {"name": "signal_update", "type": "Learning", "desc": "Lưu bài học chiến lược cho chu kỳ sau"},
        ],
    },
}

DEFAULT_PIPELINE_SETTINGS["retrieval"] = {
    "rag_v2_enabled": False,
    "collection_name": "marketing_knowledge_v2",
    "bm25_index_filename": "bm25_index_v2.json",
    "retrieval_mode": "hybrid",
    "dense_top_k": 20,
    "bm25_top_k": 20,
    "final_top_k": 5,
    "rrf_k": 60,
    "dense_weight": 0.5,
    "bm25_weight": 0.5,
    "max_chunks_per_source": 2,
    "verification_filters": ["verified", "pending_review"],
    "allow_partial_degradation": True,
}

# --- LOGGING CONFIGURATION ---
LOG_FORMAT = "[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s"
LOG_FILE = LOGS_DIR / "system.log"


def setup_logging(name: str = "ai_marketing"):
    """Centralized logging setup for both console and file."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        if hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass
        file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logger.addHandler(file_handler)

        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logger.addHandler(console_handler)

    return logger


def _merge_settings(base: dict, override: dict) -> dict:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge_settings(base[key], value)
        else:
            base[key] = value
    return base


def load_pipeline_settings(config_path: str | Path | None = None) -> dict:
    """Load runtime configuration with a file-based override and safe defaults."""
    logger = logging.getLogger("config_loader")
    settings = deepcopy(DEFAULT_PIPELINE_SETTINGS)
    path = Path(config_path) if config_path else PIPELINE_CONFIG_PATH

    if path.exists():
        try:
            overrides = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(overrides, dict):
                _merge_settings(settings, overrides)
            else:
                logger.warning("Pipeline config %s is not a JSON object. Using defaults.", path)
        except Exception as exc:
            logger.warning("Cannot read pipeline config %s: %s. Using defaults.", path, exc)

    regions = settings.get("analysis", {}).get("allowed_regions", [])
    if not isinstance(regions, list) or not regions:
        settings["analysis"]["allowed_regions"] = DEFAULT_PIPELINE_SETTINGS["analysis"]["allowed_regions"][:]

    pipeline = settings.get("pipeline", {})
    if not pipeline.get("market_topic"):
        pipeline["market_topic"] = DEFAULT_PIPELINE_SETTINGS["pipeline"]["market_topic"]
    if not pipeline.get("report_prefix"):
        pipeline["report_prefix"] = DEFAULT_PIPELINE_SETTINGS["pipeline"]["report_prefix"]

    return settings


def provider_has_credentials(provider_config: dict) -> bool:
    for env_key in provider_config.get("env_keys", []):
        if os.getenv(env_key):
            return True
    return False


def get_runtime_model_info(settings: dict | None = None) -> dict:
    settings = settings or load_pipeline_settings()
    llm = settings["llm"]
    primary = llm["primary"]
    backup = llm["backup"]
    dashboard = settings["dashboard"]

    return {
        "primary_model": {
            "name": primary["name"],
            "provider": primary["provider"],
            "model_id": primary["model_id"].split("/", 1)[-1],
            "parameters": primary["parameters"],
            "temperature": llm["temperature"],
            "context_window": primary["context_window"],
            "api_connected": provider_has_credentials(primary),
        },
        "orchestrator": {
            "name": dashboard["orchestrator"]["name"],
            "version": dashboard["orchestrator"]["version"],
            "agents": dashboard["agents"],
        },
        "tools": dashboard["tools"],
        "backup_provider": {
            "name": backup["provider"],
            "api_connected": provider_has_credentials(backup),
        },
        "telemetry_enabled": TELEMETRY_ENABLED,
    }


# --- VALIDATION ---
def validate_config():
    """Validates that critical environment variables and files exist."""
    logger = setup_logging("config_validator")
    settings = load_pipeline_settings()

    primary = settings["llm"]["primary"]
    backup = settings["llm"]["backup"]
    if not (provider_has_credentials(primary) or provider_has_credentials(backup)):
        expected = primary["env_keys"] + backup["env_keys"]
        logger.error("CRITICAL ERROR: Missing environment variables: %s", ", ".join(expected))
        logger.error("Please check your .env file.")
        sys.exit(1)

    if not DATABASE_PATH.exists():
        logger.warning("Database not found at %s. Initializing demo dataset...", DATABASE_PATH)
        try:
            from src.init_db import init_db
            init_db(str(DATABASE_PATH))
        except Exception as exc:
            logger.error("CRITICAL ERROR: Failed to initialize database at %s: %s", DATABASE_PATH, exc)
            sys.exit(1)

    logger.info("Configuration validated successfully.")


def validate_runtime_environment(
    *,
    settings: dict | None = None,
    data_dir: Path | None = None,
    database_path: Path | None = None,
    mock_mode: bool | None = None,
    rag_v2_enabled: bool | None = None,
) -> dict:
    """Validate runtime mode, provider credentials, RAG v2 readiness, and SQLite presence."""
    cfg = settings or load_pipeline_settings()
    base_data = Path(data_dir or DATA_DIR)
    db_path = Path(database_path or DATABASE_PATH)

    if mock_mode is None:
        mock_mode = _is_truthy(os.getenv("ENABLE_MOCK_LLM", "true"))
    if rag_v2_enabled is None:
        raw_rag_env = os.getenv("RAG_V2_ENABLED")
        if raw_rag_env is not None and raw_rag_env.strip():
            rag_v2_enabled = _is_truthy(raw_rag_env)
        else:
            rag_v2_enabled = bool((cfg.get("retrieval") or {}).get("rag_v2_enabled", False))

    has_any_key = any(
        bool((os.getenv(k) or "").strip())
        for k in ("NVIDIA_NIM_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY")
    )

    warnings: list[str] = []
    errors: list[str] = []

    if not mock_mode and not has_any_key:
        msg = "Live mode (ENABLE_MOCK_LLM=false) requires at least one LLM provider API key."
        warnings.append(msg)
        errors.append(msg)

    if rag_v2_enabled and not (base_data / "knowledge_lifecycle.db").exists():
        warnings.append("RAG v2 enabled but knowledge_lifecycle.db is missing. Run 'python -m src.rag.bootstrap'.")

    if not db_path.exists():
        errors.append(f"Marketing SQLite database not found at {db_path}.")

    return {
        "ok": len(errors) == 0,
        "version": APP_VERSION,
        "mode": "mock" if mock_mode else "live",
        "rag_v2_enabled": rag_v2_enabled,
        "has_provider_key": has_any_key,
        "warnings": warnings,
        "errors": errors,
    }


# Initialize a default logger for the module
logger = setup_logging()
