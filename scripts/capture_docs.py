"""Serve synthetic data on a private loopback port for the Playwright docs capture."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

import uvicorn

ROOT = Path(__file__).resolve().parents[1]


def capture(data: Path) -> None:
    os.environ.update(
        DATA_DIR=str(data),
        CORE_DATABASE_URL=str(data / "raw" / "marketing_intelligence.db"),
        LOGS_DIR=str(data / "logs"),
        ENABLE_MOCK_LLM="true",
        ENABLE_LLM_REPORT_WRITER="false",
        DDGS_ENABLED="false",
        SERVE_FRONTEND_DIST="true",
        RAG_V2_ENABLED="true",
        HF_HUB_OFFLINE="1",
        ANONYMIZED_TELEMETRY="false",
    )
    for key in ("NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY"):
        os.environ[key] = ""

    sys.path.insert(0, str(ROOT))
    from src.rag.bootstrap import bootstrap_knowledge_v2

    source = data / "raw" / "marketing_content"
    source.mkdir(parents=True, exist_ok=True)
    for name in ("mock_campaign_guideline.txt", "mock_brand_playbook.txt"):
        (source / name).write_bytes((ROOT / "data" / "raw" / "marketing_content" / name).read_bytes())
    summary = bootstrap_knowledge_v2(source_dir=source, output_dir=data)
    if summary["sync_status"] != "SYNCED" or not summary["published_chunks"]:
        raise RuntimeError("Demo index was not built")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config("app:app", log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(600):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("Demo API failed to start")
                time.sleep(0.1)
            else:
                raise TimeoutError("Demo API startup timed out")
            subprocess.run(
                ["node", "scripts/capture_docs_assets.mjs", f"http://127.0.0.1:{sock.getsockname()[1]}"],
                cwd=ROOT / "frontend", check=True, timeout=180,
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    # Keep DB handles in the child so Windows can delete the temp files after exit.
    if len(sys.argv) == 1:
        with tempfile.TemporaryDirectory(prefix="aimi-docs-") as directory:
            subprocess.run([sys.executable, __file__, directory], cwd=ROOT, check=True)
    else:
        target = Path(sys.argv[1])
        if (
            target.parent.resolve() != Path(tempfile.gettempdir()).resolve()
            or not target.name.startswith("aimi-docs-")
            or any(target.iterdir())
        ):
            raise ValueError("Expected a new, empty capture directory")
        capture(target)
