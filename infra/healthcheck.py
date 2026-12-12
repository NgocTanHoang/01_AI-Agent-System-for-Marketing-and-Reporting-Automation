#!/usr/bin/env python3
"""Health checks for local/Docker runtime."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
from tempfile import NamedTemporaryFile
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


REQUIRED_DIRS = [
    Path("data/raw/marketing_content"),
    Path("data/processed"),
    Path("logs"),
]
WRITABLE_DIRS = {Path("data/processed"), Path("logs")}

REQUIRED_MODULES = {
    "web": [
        "dotenv",
        "fastapi",
        "uvicorn",
        "markdown",
        "openai",
        "ddgs",
        "pydantic",
        "yaml",
        "openpyxl",
        "docx",
        "python_multipart",
    ],
    "worker": [
        "dotenv",
        "openai",
        "ddgs",
        "tabulate",
        "chromadb",
        "pydantic",
        "yaml",
        "openpyxl",
        "docx",
    ],
}

OPTIONAL_VECTOR_MODULES = [
    "chromadb",
    "sentence_transformers",
    "torch",
]


def _is_truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def get_required_modules(mode: str) -> list[str]:
    modules = list(REQUIRED_MODULES[mode])
    if mode == "worker" and _is_truthy(os.getenv("HEALTHCHECK_REQUIRE_VECTOR_MODULES")):
        modules.extend(module for module in OPTIONAL_VECTOR_MODULES if module not in modules)
    return modules


def check_required_directories() -> tuple[bool, str]:
    for directory in REQUIRED_DIRS:
        if not directory.exists() or not directory.is_dir():
            return False, f"Directory missing: {directory}"

        if directory not in WRITABLE_DIRS:
            continue
        try:
            with NamedTemporaryFile(dir=directory):
                pass
        except OSError as exc:
            return False, f"Directory not writable: {directory} ({exc})"

    return True, "Directories are present and writable"


def check_required_modules(mode: str) -> tuple[bool, list[str]]:
    missing = []
    for module_name in get_required_modules(mode):
        try:
            importlib.import_module(module_name)
        except ImportError:
            missing.append(module_name)
    return len(missing) == 0, missing


def check_health_endpoint(url: str) -> tuple[bool, str]:
    try:
        with urlopen(url, timeout=5) as response:
            if response.status != 200:
                return False, f"Health endpoint returned {response.status}"
            body = json.load(response)
            if not isinstance(body, dict) or body.get("status") not in {"ready", "healthy"}:
                return False, "Health endpoint reports an unhealthy status"
            if body.get("database_ok") is False:
                return False, "Marketing database is not ready"
            return True, "Health endpoint reports ready"
    except URLError as exc:
        return False, f"Health endpoint unreachable: {exc}"
    except (ValueError, OSError):
        return False, "Health endpoint returned an invalid response"


def main() -> int:
    parser = argparse.ArgumentParser(description="Health check for AI Marketing Intelligence Platform")
    parser.add_argument("--mode", choices=["web", "worker"], default=os.getenv("HEALTHCHECK_MODE", "web"))
    parser.add_argument(
        "--url",
        default=os.getenv("HEALTHCHECK_URL", "http://127.0.0.1:8000/api/ready"),
        help="Health endpoint URL for web mode",
    )
    args = parser.parse_args()

    print(f"[{datetime.now().isoformat()}] Performing {args.mode} health check...")

    checks: list[tuple[str, bool, str]] = []

    if args.mode == "worker":
        dirs_ok, dirs_msg = check_required_directories()
        checks.append(("Directories", dirs_ok, dirs_msg))

    modules_ok, missing_modules = check_required_modules(args.mode)
    checks.append(
        (
            "Python Modules",
            modules_ok,
            "All required modules available" if modules_ok else f"Missing modules: {missing_modules}",
        )
    )

    if args.mode == "web":
        health_ok, health_msg = check_health_endpoint(args.url)
        checks.append(("HTTP Health Endpoint", health_ok, health_msg))

    failures = [name for name, ok, _ in checks if not ok]
    for name, ok, message in checks:
        prefix = "OK" if ok else "ERROR"
        print(f"{prefix}: {name} - {message}")

    if failures:
        print(f"STATUS: UNHEALTHY ({', '.join(failures)})")
        return 1

    print("STATUS: HEALTHY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
