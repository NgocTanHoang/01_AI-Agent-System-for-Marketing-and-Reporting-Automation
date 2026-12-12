from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import PROCESSED_DATA_DIR
from src.core.capability_eval import CHART_CASES, ChartCapabilityTool, configure_mode, dump_json, fetch_snapshot_and_metrics


def run_chart_cases(mode: str = "mock") -> dict[str, object]:
    configure_mode(mode)
    repository, snapshot, metrics = fetch_snapshot_and_metrics()
    del repository
    del snapshot

    tool = ChartCapabilityTool()
    specs = tool.build_specs(metrics)
    output_dir = (PROCESSED_DATA_DIR / "capability_eval") / Path("chart_specs")
    output_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, object]] = []
    for display_name, key in CHART_CASES:
        spec = specs[key]
        valid, issues = tool.validate_spec(spec)
        spec_path = output_dir / f"{key}.json"
        dump_json(spec_path, spec)
        results.append(
            {
                "chart_name": display_name,
                "valid": valid,
                "issues": issues,
                "chart_type": spec["chart_type"],
                "labels_count": len(spec["labels"]),
                "datasets_count": len(spec["datasets"]),
                "sample_spec_path": str(spec_path),
                "status": "pass" if valid else "fail",
            }
        )

    payload = {
        "mode": mode,
        "passed": all(item["status"] == "pass" for item in results),
        "results": results,
    }
    dump_json((PROCESSED_DATA_DIR / "capability_eval") / Path("chart_capability_results.json"), payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run focused chart capability tests.")
    parser.add_argument("--mode", default="mock", choices=["mock", "live"])
    args = parser.parse_args()

    payload = run_chart_cases(mode=args.mode)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
