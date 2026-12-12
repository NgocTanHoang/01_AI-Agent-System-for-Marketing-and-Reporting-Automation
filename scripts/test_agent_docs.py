from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import PROCESSED_DATA_DIR
from src.core.capability_eval import DOCUMENT_QUESTIONS, DocumentCapabilityTool, dump_json


def run_document_cases() -> dict[str, object]:
    tool = DocumentCapabilityTool(Path.cwd())
    results = []
    for question in DOCUMENT_QUESTIONS:
        result = tool.answer(question)
        result["status"] = "pass" if result.get("status") == "pass" and result.get("file_path") and result.get("evidence") else "fail"
        results.append(result)

    payload = {
        "passed": all(item["status"] == "pass" for item in results),
        "results": results,
    }
    dump_json((PROCESSED_DATA_DIR / "capability_eval") / Path("document_capability_results.json"), payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run focused document reading capability tests.")
    parser.parse_args()

    payload = run_document_cases()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
