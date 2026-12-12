from __future__ import annotations

import time

from src.core.tool_registry import (
    ComputeMetricsInput,
    ToolPermission,
    ToolRegistry,
    ToolSpec,
    build_default_tool_registry,
)
from src.init_db import init_db
from src.core.repository import DatabaseTool


def test_tool_registry_executes_deterministic_tools_and_enforces_boundaries(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")
    registry = build_default_tool_registry(repository=repo)

    assert "compute_metrics" in registry.list_tools()
    assert "evaluate_formula" in registry.list_tools()

    # Valid formula evaluation
    res_asp = registry.execute("evaluate_formula", {"formula_id": "formula.asp", "variables": {"revenue": 1000, "units_sold": 10}})
    assert res_asp.ok is True
    assert res_asp.data["value"] == 100.0

    # Invalid input schema
    bad_res = registry.execute("sql_query", {"query": ""})
    assert bad_res.ok is False
    assert bad_res.error_type == "validation_error"

    # Permission denial
    denied = registry.execute(
        "web_search",
        {"query": "smartphone"},
        caller_permissions={ToolPermission.READ_ONLY_DB, ToolPermission.COMPUTE},
    )
    assert denied.ok is False
    assert denied.error_type == "permission_denied"


def test_tool_registry_enforces_timeout():
    registry = ToolRegistry()

    def slow_handler(inp: ComputeMetricsInput):
        time.sleep(0.5)
        return {"ok": True}

    registry.register(
        ToolSpec(
            name="slow_tool",
            description="Slow test tool",
            input_schema=ComputeMetricsInput,
            output_schema=None,
            permission=ToolPermission.COMPUTE,
            timeout_seconds=0.05,
            handler=slow_handler,
        )
    )
    res = registry.execute("slow_tool", {"snapshot": {}})
    assert res.ok is False
    assert res.error_type == "timeout_error"
