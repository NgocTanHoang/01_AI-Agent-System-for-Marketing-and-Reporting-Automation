from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
REQUIRED_DIRS = [
    PROJECT_ROOT / "data",
    PROJECT_ROOT / "data" / "raw",
    PROJECT_ROOT / "data" / "processed",
    PROJECT_ROOT / "logs",
    FRONTEND_DIR,
]


def check_python() -> list[str]:
    issues = []
    if sys.version_info < (3, 11):
        issues.append(f"Python 3.11+ is required. Current: {sys.version.split()[0]}")
    return issues


def check_command(name: str, required: bool = True) -> list[str]:
    if shutil.which(name):
        return []
    if required:
        return [f"Missing required command: {name}"]
    return []


def ensure_dirs() -> list[str]:
    notes = []
    for directory in REQUIRED_DIRS:
        directory.mkdir(parents=True, exist_ok=True)
        notes.append(f"Ready: {directory}")
    return notes


def env_summary() -> list[str]:
    env_path = PROJECT_ROOT / ".env"
    env_local_path = PROJECT_ROOT / ".env.local"
    if env_path.exists():
        source = ".env"
    elif env_local_path.exists():
        source = ".env.local"
    else:
        source = "defaults (mock mode)"
    return [
        f"Environment source: {source}",
        f"ENABLE_MOCK_LLM={os.getenv('ENABLE_MOCK_LLM', 'true')}",
        f"DDGS_ENABLED={os.getenv('DDGS_ENABLED', 'false')}",
    ]


def main() -> int:
    errors = []
    warnings = []

    errors.extend(check_python())
    errors.extend(check_command("npm"))
    if not shutil.which("docker"):
        warnings.append("Optional command not found: docker")

    print("Preflight checks")
    print("---------------")
    for line in ensure_dirs():
        print(line)
    for line in env_summary():
        print(line)

    if errors:
        print("\nErrors:")
        for item in errors:
            print(f"- {item}")
        return 1

    if warnings:
        print("\nWarnings:")
        for item in warnings:
            print(f"- {item}")

    print("\nPreflight passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
