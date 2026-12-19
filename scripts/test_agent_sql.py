from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import PROCESSED_DATA_DIR
from src.core.capability_eval import SQL_CASES, SQLCapabilityAgent, SQLSafetyValidator, configure_mode, dump_json, ensure_database, execute_sql


def run_sql_cases(mode: str = "mock") -> dict[str, object]:
    configure_mode(mode)
    repository = ensure_database()
    agent = SQLCapabilityAgent()
    results: list[dict[str, object]] = []

    for case in SQL_CASES:
        sql = agent.generate_sql(case.question)
        safe, issues = SQLSafetyValidator.validate(sql)
        rows = execute_sql(repository, sql) if safe else []
        sample = rows[:3]
        returned_columns = tuple(sample[0].keys()) if sample else tuple()
        columns_ok = all(column in returned_columns for column in case.expected_columns) if sample else False
        result = {
            "question": case.question,
            "generated_sql": sql,
            "safe": safe,
            "safety_issues": issues,
            "executed": safe and bool(rows),
            "rows_returned": len(rows),
            "expected_columns": list(case.expected_columns),
            "returned_columns": list(returned_columns),
            "columns_ok": columns_ok,
            "result_sample": sample,
            "status": "pass" if safe and bool(rows) and columns_ok else "fail",
        }
        results.append(result)

    payload = {
        "mode": mode,
        "passed": all(item["status"] == "pass" for item in results),
        "results": results,
    }
    dump_json((PROCESSED_DATA_DIR / "capability_eval") / Path("sql_capability_results.json"), payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run focused SQL capability tests.")
    parser.add_argument("--mode", default="mock", choices=["mock", "live"])
    args = parser.parse_args()

    payload = run_sql_cases(mode=args.mode)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
