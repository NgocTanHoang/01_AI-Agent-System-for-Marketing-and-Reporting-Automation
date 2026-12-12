from __future__ import annotations

import sys
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def pytest_configure(config):
    # App modules are imported during collection, before tmp_path fixtures exist.
    # Redirect their default writable paths before any application import.
    temp = TemporaryDirectory(prefix="marketing-pytest-", ignore_cleanup_errors=True)
    root = Path(temp.name)
    env = pytest.MonkeyPatch()
    config.add_cleanup(temp.cleanup)
    config.add_cleanup(env.undo)
    sample = PROJECT_ROOT / "data" / "raw" / "marketing_content"
    if sample.is_dir():
        copytree(sample, root / "data" / "raw" / "marketing_content")
    env.setenv("DATA_DIR", str(root / "data"))
    env.setenv("LOGS_DIR", str(root / "logs"))
    env.setenv("CORE_DATABASE_URL", str(root / "data" / "raw" / "marketing_intelligence.db"))
    env.setenv("ENABLE_MOCK_LLM", "true")
    env.setenv("DDGS_ENABLED", "false")
    env.setenv("HF_HUB_OFFLINE", "1")
    env.setenv("TRANSFORMERS_OFFLINE", "1")
    for key in ("NVIDIA_NIM_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY"):
        env.setenv(key, "")
