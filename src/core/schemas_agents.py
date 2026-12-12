from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class BaseAgentStructuredOutput(BaseModel):
    """Structured output contract separating verified facts, metrics, frameworks, assumptions, and missing info."""

    verified_observations: list[str] = Field(default_factory=list)
    calculated_metrics: dict[str, Any] = Field(default_factory=dict)
    applied_frameworks: list[str] = Field(default_factory=list)
    framework_applicability_rationale: str | None = None
    framework_interpretation: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    abstention_status: str | None = None
    confidence: Literal["high", "medium", "low"] = "medium"

    def to_markdown(self) -> str:
        bullets: list[str] = []
        for item in self.verified_observations:
            bullets.append(f"- {item}")
        for item in self.framework_interpretation:
            bullets.append(f"- {item}")
        for item in self.recommendations:
            bullets.append(f"- {item}")
        if self.missing_information:
            bullets.append(f"- Missing data: {'; '.join(self.missing_information)}")
        return "\n".join(bullets) if bullets else "- No observations available."


class AnalysisResult(BaseAgentStructuredOutput):
    key_findings: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [f"- {item}" for item in (self.key_findings or self.verified_observations)]
        for risk in self.risk_flags:
            lines.append(f"- Risk: {risk}")
        if self.missing_information:
            lines.append(f"- Missing data: {'; '.join(self.missing_information)}")
        return "\n".join(lines) if lines else super().to_markdown()


class MarketResearchResult(BaseAgentStructuredOutput):
    market_signals: list[str] = Field(default_factory=list)
    competitor_moves: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [f"- {item}" for item in (self.market_signals or self.verified_observations)]
        for move in self.competitor_moves:
            lines.append(f"- Competitor signal: {move}")
        return "\n".join(lines) if lines else super().to_markdown()


class CampaignAnalysisResult(BaseAgentStructuredOutput):
    top_campaign: str | None = None
    weakest_campaign: str | None = None
    budget_recommendations: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [f"- {item}" for item in self.verified_observations]
        lines.extend(f"- {item}" for item in self.budget_recommendations)
        return "\n".join(lines) if lines else super().to_markdown()


class ProductStrategyResult(BaseAgentStructuredOutput):
    hero_sku: str | None = None
    remediation_sku: str | None = None
    portfolio_actions: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [f"- {item}" for item in (self.portfolio_actions or self.recommendations)]
        return "\n".join(lines) if lines else super().to_markdown()


class CreativeResearchResult(BaseAgentStructuredOutput):
    competitive_intelligence: list[str] = Field(default_factory=list)
    short_form_hooks: list[str] = Field(default_factory=list)
    concept_proposals: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        sections: list[str] = []
        if self.competitive_intelligence:
            sections.append("### Competitive Intelligence")
            sections.extend(f"- {item}" for item in self.competitive_intelligence)
        if self.short_form_hooks:
            sections.append("\n### Creative Hooks for Short-Form Content")
            sections.extend(f"- {item}" for item in self.short_form_hooks)
        if self.concept_proposals:
            sections.append("\n### Concept Proposals")
            sections.extend(f"- {item}" for item in self.concept_proposals)
        return "\n".join(sections).strip() if sections else super().to_markdown()


class FinalInsightReport(BaseAgentStructuredOutput):
    strategic_conclusions: list[str] = Field(default_factory=list)
    immediate_actions: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [f"- {item}" for item in (self.strategic_conclusions or self.verified_observations)]
        for act in self.immediate_actions:
            lines.append(f"- {act}")
        return "\n".join(lines) if lines else super().to_markdown()
