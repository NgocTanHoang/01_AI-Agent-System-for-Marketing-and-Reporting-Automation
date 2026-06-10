from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def http_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    request = Request(url, data=data, headers=headers, method=method)
    with urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for_health(base_url: str, timeout_seconds: int) -> dict:
    deadline = time.time() + timeout_seconds
    last_error = None
    while time.time() < deadline:
        try:
            return http_json(urljoin(base_url, "api/health"))
        except Exception as exc:  # pragma: no cover - depends on startup timing
            last_error = exc
            time.sleep(2)
    raise SystemExit(f"Backend did not become healthy in time: {last_error}")


def start_server(port: int, env: dict[str, str]) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a local MVP smoke test.")
    parser.add_argument("--port", type=int, default=8030)
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--startup-timeout", type=int, default=45)
    parser.add_argument("--pipeline-timeout", type=int, default=300)
    args = parser.parse_args()

    env = os.environ.copy()
    if args.mode == "mock":
        env["ENABLE_MOCK_LLM"] = "true"
        env["DDGS_ENABLED"] = "false"
    else:
        env["ENABLE_MOCK_LLM"] = "false"
        env["DDGS_ENABLED"] = "true"

    env["ENABLE_LLM_REPORT_WRITER"] = "false"
    env["PYTHONUTF8"] = "1"

    subprocess.run([sys.executable, str(PROJECT_ROOT / "scripts" / "load_demo_data.py"), "--if-missing"], cwd=PROJECT_ROOT, check=True, env=env)

    proc = start_server(args.port, env)
    base_url = f"http://127.0.0.1:{args.port}/"
    try:
        health = wait_for_health(base_url, args.startup_timeout)
        model_info = http_json(urljoin(base_url, "api/model-info"))
        run = http_json(urljoin(base_url, "api/run-pipeline"), method="POST", payload={})
        run_id = run["run_id"]

        deadline = time.time() + args.pipeline_timeout
        status = {}
        while time.time() < deadline:
            status = http_json(urljoin(base_url, "api/pipeline-status"))
            if status.get("status") in {"COMPLETED", "FAILED"}:
                break
            time.sleep(2)
        if status.get("status") != "COMPLETED":
            raise SystemExit(f"Pipeline smoke failed: {status}")

        dashboard = http_json(urljoin(base_url, "api/dashboard-data"))
        reports = http_json(urljoin(base_url, "api/reports"))
        run_history = http_json(urljoin(base_url, "api/run-history"))
        logs = http_json(urljoin(base_url, f"api/agent-logs?run_id={run_id}"))
        report = http_json(urljoin(base_url, f"api/report/{reports['reports'][0]['id']}"))

        if not dashboard.get("kpi_cards"):
            raise SystemExit("Dashboard smoke failed: kpi_cards is empty")
        if not report.get("content", "").startswith("# AI Marketing Intelligence Report"):
            raise SystemExit("Report smoke failed: missing report header")
        if not run_history.get("runs"):
            raise SystemExit("Run history smoke failed: no runs returned")

        summary = {
            "mode": args.mode,
            "health": {
                "status": health.get("status"),
                "mock_mode": health.get("mock_mode"),
            },
            "model_router": model_info.get("router"),
            "run_id": run_id,
            "report_filename": report.get("filename"),
            "recommendation_count": len(dashboard.get("recommendations", [])),
            "log_count": len(logs.get("logs", [])),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - process cleanup
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
