from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import PROCESSED_DATA_DIR
from src.core.capability_eval import ANALYSIS_TASKS, AnalysisCapabilityAgent, NUMERIC_TOKEN_PATTERN, UNSUPPORTED_METRIC_PATTERN, configure_mode, dump_json, fetch_snapshot_and_metrics


def _contains_real_name(text: str, names: set[str]) -> bool:
    lowered = text.lower()
    return any(name.lower() in lowered for name in names)


def _mentions_two_numeric_kpis(text: str) -> bool:
    return len(NUMERIC_TOKEN_PATTERN.findall(text)) >= 2


def _has_recommendation_and_rationale(text: str) -> bool:
    lowered = text.lower()
    return "recommendation:" in lowered and "rationale:" in lowered


def _invents_unsupported_metrics(text: str) -> bool:
    lowered = text.lower()
    if "not available" in lowered or "unavailable" in lowered:
        return False
    return bool(UNSUPPORTED_METRIC_PATTERN.search(text))


def run_analysis_cases(mode: str = "mock") -> dict[str, object]:
    configure_mode(mode)
    repository, snapshot, metrics = fetch_snapshot_and_metrics()
    del repository
    del snapshot

    agent = AnalysisCapabilityAgent()
    campaign_names = {row["campaign_name"] for row in metrics["campaign_success_score"]["top_campaigns"]}
    product_names = set(metrics["product_units"].keys())
    all_names = campaign_names | product_names

    results: list[dict[str, object]] = []
    for task in ANALYSIS_TASKS:
        output = agent.generate(task, metrics)
        valid_name = _contains_real_name(output, all_names)
        valid_numbers = _mentions_two_numeric_kpis(output)
        valid_guidance = _has_recommendation_and_rationale(output)
        unsupported = _invents_unsupported_metrics(output)
        result = {
            "task": task,
            "output": output,
            "mentions_real_name": valid_name,
            "mentions_two_kpis": valid_numbers,
            "includes_recommendation_and_rationale": valid_guidance,
            "invents_unsupported_metrics": unsupported,
            "status": "pass" if valid_name and valid_numbers and valid_guidance and not unsupported else "fail",
        }
        results.append(result)

    payload = {
        "mode": mode,
        "passed": all(item["status"] == "pass" for item in results),
        "results": results,
    }
    dump_json((PROCESSED_DATA_DIR / "capability_eval") / Path("analysis_capability_results.json"), payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run focused data analysis capability tests.")
    parser.add_argument("--mode", default="mock", choices=["mock", "live"])
    args = parser.parse_args()

    payload = run_analysis_cases(mode=args.mode)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
