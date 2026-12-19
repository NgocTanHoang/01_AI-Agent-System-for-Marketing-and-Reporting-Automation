from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.test_agent_analysis import run_analysis_cases
from scripts.test_agent_charts import run_chart_cases
from scripts.test_agent_docs import run_document_cases
from scripts.test_agent_sql import run_sql_cases


def main() -> int:
    parser = argparse.ArgumentParser(description="Run focused agent capability tests.")
    parser.add_argument("--mode", default="mock", choices=["mock", "live"])
    args = parser.parse_args()

    sql = run_sql_cases(mode=args.mode)
    analysis = run_analysis_cases(mode=args.mode)
    charts = run_chart_cases(mode=args.mode)
    documents = run_document_cases()

    payload = {
        "sql": sql,
        "analysis": analysis,
        "charts": charts,
        "documents": documents,
        "overall_status": "pass" if all([sql["passed"], analysis["passed"], charts["passed"], documents["passed"]]) else "fail",
    }

    print(f"SQL capability: {'PASS' if sql['passed'] else 'FAIL'}")
    print(f"Analysis capability: {'PASS' if analysis['passed'] else 'FAIL'}")
    print(f"Chart capability: {'PASS' if charts['passed'] else 'FAIL'}")
    print(f"Document capability: {'PASS' if documents['passed'] else 'FAIL'}")
    print(f"Overall: {payload['overall_status'].upper()}")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
