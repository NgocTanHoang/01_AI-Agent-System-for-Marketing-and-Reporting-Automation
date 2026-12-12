from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from src.config import CONFIG_DIR

logger = logging.getLogger("prompt_registry")


class PromptTemplate(BaseModel):
    prompt_id: str = Field(..., min_length=2)
    version: str = Field(..., min_length=1)
    task: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    system_instruction: str = Field(..., min_length=1)
    user_template: str = Field(..., min_length=1)
    output_schema_name: str | None = None
    compatible_models: list[str] = Field(default_factory=list)
    domain_refs: list[str] = Field(default_factory=list)
    framework_instructions: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class PromptRegistry:
    """Versioned prompt registry loading YAML templates from config/prompts/."""

    def __init__(self, prompts_dir: str | Path | None = None) -> None:
        self.prompts_dir = Path(prompts_dir) if prompts_dir else (CONFIG_DIR / "prompts")
        self._templates: dict[str, PromptTemplate] = {}
        self.reload()

    def reload(self) -> None:
        self._templates.clear()
        if not self.prompts_dir.exists():
            logger.warning("Prompts directory does not exist: %s", self.prompts_dir)
            return

        for yaml_path in sorted(self.prompts_dir.glob("*.yaml")):
            raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
            if not raw:
                continue
            items = raw.get("prompts", [raw]) if isinstance(raw, dict) and "prompts" in raw else [raw]
            for item in items:
                tpl = PromptTemplate.model_validate(item)
                self._templates[tpl.prompt_id] = tpl

    def get(self, prompt_id: str) -> PromptTemplate:
        if prompt_id not in self._templates:
            raise KeyError(f"Prompt template not found: '{prompt_id}'")
        return self._templates[prompt_id]

    def list_prompts(self) -> list[PromptTemplate]:
        return list(self._templates.values())

    def render(self, prompt_id: str, **variables: Any) -> tuple[str, str, PromptTemplate]:
        tpl = self.get(prompt_id)
        try:
            rendered_user = tpl.user_template.format(**variables)
        except KeyError as exc:
            raise ValueError(f"Missing variable {exc} for prompt '{prompt_id}'") from exc

        system_parts = [tpl.system_instruction.strip()]
        if tpl.framework_instructions.strip():
            system_parts.append(tpl.framework_instructions.strip())
        if tpl.domain_refs:
            system_parts.append(f"Referenced domain knowledge IDs: {', '.join(tpl.domain_refs)}")
        return "\n\n".join(system_parts), rendered_user, tpl
