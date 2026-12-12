from __future__ import annotations

import pytest

from src.core.prompts import PromptRegistry


def test_prompt_registry_loads_and_renders_default_templates():
    registry = PromptRegistry()
    prompts = registry.list_prompts()
    assert len(prompts) >= 6

    sys_prompt, user_prompt, tpl = registry.render(
        "data_analyst",
        metrics_summary={"revenue": 1000},
        routed_context="SQL evidence",
    )
    assert tpl.version == "1.1.0"
    assert "metric.asp" in sys_prompt
    assert "1000" in user_prompt


def test_prompt_registry_raises_on_missing_variable_or_unknown_id():
    registry = PromptRegistry()
    with pytest.raises(KeyError):
        registry.get("nonexistent_prompt_xyz")

    with pytest.raises(ValueError, match="Missing variable"):
        registry.render("data_analyst", metrics_summary={})
