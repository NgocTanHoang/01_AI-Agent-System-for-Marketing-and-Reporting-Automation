from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, model_validator

from src.core.knowledge.taxonomy import (
    DataAvailabilityStatus,
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
    VerificationStatus,
)


class BaseKnowledgeItem(BaseModel):
    """Common metadata contract shared by all 11 marketing knowledge types."""

    knowledge_id: str = Field(..., min_length=2)
    name: str = Field(..., min_length=2)
    knowledge_type: KnowledgeType
    domain: MarketingDomain
    category: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    definition: str = Field(..., min_length=1)
    applicability: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    source: str = Field(..., min_length=1)
    source_url: str | None = None
    author_or_organization: str = Field(..., min_length=1)
    publication_date: str | None = None
    last_verified_at: str | None = None
    version: str = Field(default="1.0.0", min_length=1)
    language: str = Field(default="en", min_length=2)
    reliability_level: ReliabilityLevel
    source_tier: KnowledgeSourceTier
    origin_category: KnowledgeOriginCategory
    verification_status: VerificationStatus = VerificationStatus.PENDING_REVIEW

    @model_validator(mode="after")
    def _enforce_provenance_quarantine(self) -> "BaseKnowledgeItem":
        if (
            self.source_tier == KnowledgeSourceTier.LLM_GENERATED
            or self.origin_category == KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED
        ):
            if self.verification_status == VerificationStatus.VERIFIED:
                raise ValueError("LLM-generated or unverified content cannot be marked as verified.")
            if self.reliability_level in {
                ReliabilityLevel.VERIFIED_AUTHORITATIVE,
                ReliabilityLevel.PEER_REVIEWED_OR_ESTABLISHED,
            }:
                raise ValueError("LLM-generated or unverified content cannot have authoritative reliability.")

        if (
            self.origin_category == KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET
            and self.reliability_level == ReliabilityLevel.VERIFIED_AUTHORITATIVE
        ):
            raise ValueError("Synthetic project dataset items cannot be labeled VERIFIED_AUTHORITATIVE.")

        if self.verification_status == VerificationStatus.UNVERIFIED and self.last_verified_at is not None:
            raise ValueError("Unverified items must have last_verified_at=None.")

        return self


class FrameworkKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.FRAMEWORK] = KnowledgeType.FRAMEWORK
    purpose: str = Field(..., min_length=1)
    inputs: list[str] = Field(default_factory=list)
    steps: list[str] = Field(..., min_length=1)
    outputs: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


class FormulaKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.FORMULA] = KnowledgeType.FORMULA
    expression: str = Field(..., min_length=1)
    required_variables: list[str] = Field(default_factory=list)
    units: str = Field(..., min_length=1)
    calculation_grain: str = Field(..., min_length=1)
    time_window: str = Field(default="dataset_window")
    denominator_rules: str = Field(..., min_length=1)
    missing_data_behavior: str = Field(..., min_length=1)
    attribution_requirements: str = Field(..., min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    deterministic_metric_key: str | None = None


class MethodologyKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.METHODOLOGY] = KnowledgeType.METHODOLOGY
    research_objective: str = Field(..., min_length=1)
    research_design: str = Field(..., min_length=1)
    data_requirements: list[str] = Field(default_factory=list)
    sampling_method: str = Field(..., min_length=1)
    procedure: list[str] = Field(..., min_length=1)
    analysis_method: str = Field(..., min_length=1)
    outputs: list[str] = Field(default_factory=list)
    validity_concerns: list[str] = Field(default_factory=list)


class DecisionRuleKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.DECISION_RULE] = KnowledgeType.DECISION_RULE
    condition: str = Field(..., min_length=1)
    required_evidence: list[str] = Field(default_factory=list)
    interpretation: str = Field(..., min_length=1)
    recommended_action: str = Field(..., min_length=1)
    scope: str = Field(..., min_length=1)
    exceptions: list[str] = Field(default_factory=list)
    confidence_requirements: str = Field(..., min_length=1)


class BenchmarkKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.BENCHMARK] = KnowledgeType.BENCHMARK
    metric_definition: str = Field(..., min_length=1)
    industry: str = Field(..., min_length=1)
    market: str = Field(..., min_length=1)
    channel: str = Field(..., min_length=1)
    segment: str = Field(..., min_length=1)
    period: str = Field(..., min_length=1)
    methodology: str = Field(..., min_length=1)
    comparability_limitations: list[str] = Field(..., min_length=1)
    value_range: str | None = None

    @model_validator(mode="after")
    def _reject_unsourced_benchmark(self) -> "BenchmarkKnowledge":
        if self.source.strip().lower() in {"unknown", "n/a", "none", "llm", "estimated"}:
            raise ValueError("Benchmarks must have an identifiable, non-fabricated source.")
        return self


class CaseStudyKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.CASE_STUDY] = KnowledgeType.CASE_STUDY
    organization: str = Field(..., min_length=1)
    industry: str = Field(..., min_length=1)
    market: str = Field(..., min_length=1)
    context: str = Field(..., min_length=1)
    objective: str = Field(..., min_length=1)
    strategy: str = Field(..., min_length=1)
    execution: list[str] = Field(..., min_length=1)
    outcomes: list[str] = Field(..., min_length=1)
    evidence: list[str] = Field(..., min_length=1)
    lessons: list[str] = Field(default_factory=list)


class ConceptKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.CONCEPT] = KnowledgeType.CONCEPT
    key_elements: list[str] = Field(default_factory=list)
    related_terms: list[str] = Field(default_factory=list)


class PrincipleKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.PRINCIPLE] = KnowledgeType.PRINCIPLE
    evidence_basis: str = Field(default="")
    counter_conditions: list[str] = Field(default_factory=list)


class TerminologyKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.TERMINOLOGY] = KnowledgeType.TERMINOLOGY
    aliases: list[str] = Field(default_factory=list)
    distinguished_from: list[str] = Field(default_factory=list)


class MetricKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.METRIC] = KnowledgeType.METRIC
    unit: str = Field(..., min_length=1)
    required_source_fields: list[str] = Field(default_factory=list)
    data_availability: DataAvailabilityStatus
    calculation_grain: str = Field(..., min_length=1)
    attribution_requirements: str = Field(..., min_length=1)
    formula_id: str | None = None
    caveats: list[str] = Field(default_factory=list)


class BestPracticeKnowledge(BaseKnowledgeItem):
    knowledge_type: Literal[KnowledgeType.BEST_PRACTICE] = KnowledgeType.BEST_PRACTICE
    channel: str = Field(default="general")
    tactical_steps: list[str] = Field(default_factory=list)
    anti_patterns: list[str] = Field(default_factory=list)


KnowledgeItem = Annotated[
    Union[
        ConceptKnowledge,
        PrincipleKnowledge,
        TerminologyKnowledge,
        FrameworkKnowledge,
        MethodologyKnowledge,
        FormulaKnowledge,
        MetricKnowledge,
        DecisionRuleKnowledge,
        BenchmarkKnowledge,
        CaseStudyKnowledge,
        BestPracticeKnowledge,
    ],
    Field(discriminator="knowledge_type"),
]
