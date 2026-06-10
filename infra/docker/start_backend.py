from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def _copy_tree_contents(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        return
    for item in source.iterdir():
        target = destination / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)


def sync_host_data() -> None:
    raw_source = Path("/host-data/raw")
    chroma_source = Path("/host-data/chromadb")
    processed_source = Path("/host-data/processed")
    logs_source = Path("/host-data/logs")

    raw_target = Path("/app/data/raw")
    chroma_target = Path("/app/data/chromadb")
    processed_target = Path("/app/data/processed")
    logs_target = Path("/app/logs")

    _copy_tree_contents(raw_source, raw_target)
    _copy_tree_contents(chroma_source, chroma_target)

    processed_target.mkdir(parents=True, exist_ok=True)
    logs_target.mkdir(parents=True, exist_ok=True)

    if processed_source.exists():
        _copy_tree_contents(processed_source, processed_target)
    if logs_source.exists():
        _copy_tree_contents(logs_source, logs_target)


def main() -> None:
    sync_host_data()
    os.execvp(
        "python",
        [
            "python",
            "-m",
            "uvicorn",
            "app:app",
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
            "--proxy-headers",
        ],
    )


if __name__ == "__main__":
    main()
