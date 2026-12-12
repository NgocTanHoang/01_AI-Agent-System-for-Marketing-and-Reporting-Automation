from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from src.core.knowledge.schemas import (
    BenchmarkKnowledge,
    DecisionRuleKnowledge,
    FormulaKnowledge,
    FrameworkKnowledge,
    KnowledgeItem,
    MetricKnowledge,
)
from src.core.knowledge.taxonomy import (
    DataAvailabilityStatus,
    KnowledgeOriginCategory,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
)


class DomainEvaluationResult(BaseModel):
    """Contract for Phase 4 domain reasoning & analytical quality evaluation."""

    metric_selection_score: float = 0.0
    calculation_accuracy_score: float = 0.0
    framework_selection_score: float = 0.0
    evidence_grounding_score: float = 0.0
    unsupported_benchmark_detected: bool = False
    missing_data_properly_flagged: bool = False
    hallucination_flags: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class BaseKnowledgeStore(ABC):
    @abstractmethod
    def get_by_id(self, knowledge_id: str) -> KnowledgeItem | None: ...

    @abstractmethod
    def filter(
        self,
        domain: MarketingDomain | None = None,
        knowledge_type: KnowledgeType | None = None,
        reliability_level: ReliabilityLevel | None = None,
        origin_category: KnowledgeOriginCategory | None = None,
        verified_only: bool = False,
    ) -> list[KnowledgeItem]: ...


class MarketingKnowledgeModule(ABC):
    @abstractmethod
    def list_concepts_and_terms(self, domain: MarketingDomain | None = None) -> list[KnowledgeItem]: ...


class FrameworkRegistry(ABC):
    @abstractmethod
    def get_framework(self, knowledge_id: str) -> FrameworkKnowledge | None: ...

    @abstractmethod
    def list_frameworks(self, domain: MarketingDomain | None = None) -> list[FrameworkKnowledge]: ...


class FormulaRegistry(ABC):
    @abstractmethod
    def get_formula(self, knowledge_id: str) -> FormulaKnowledge | None: ...

    @abstractmethod
    def resolve_formula_for_metric(self, metric_key: str) -> FormulaKnowledge | None: ...

    @abstractmethod
    def evaluate_formula(self, formula_id: str, variables: dict[str, Any]) -> dict[str, Any]: ...


class MetricsRegistry(ABC):
    @abstractmethod
    def get_metric(self, knowledge_id: str) -> MetricKnowledge | None: ...

    @abstractmethod
    def get_metric_availability(self, metric_key: str) -> DataAvailabilityStatus: ...

    @abstractmethod
    def list_metrics(self, availability: DataAvailabilityStatus | None = None) -> list[MetricKnowledge]: ...


class DecisionRulesRegistry(ABC):
    @abstractmethod
    def list_rules(self, domain: MarketingDomain | None = None) -> list[DecisionRuleKnowledge]: ...


class BenchmarkRegistry(ABC):
    @abstractmethod
    def list_benchmarks(self, channel: str | None = None, market: str | None = None) -> list[BenchmarkKnowledge]: ...


class DomainEvaluationInterface(ABC):
    @abstractmethod
    def evaluate(self, response_payload: dict[str, Any], available_fields: set[str]) -> DomainEvaluationResult: ...
