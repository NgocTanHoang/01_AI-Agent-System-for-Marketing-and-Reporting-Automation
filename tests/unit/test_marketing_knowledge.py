from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.knowledge import (
    BenchmarkKnowledge,
    ConceptKnowledge,
    DataAvailabilityStatus,
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    MarketingDomainIntelligenceLayer,
    ReliabilityLevel,
    VerificationStatus,
)


def test_taxonomy_counts_and_seed_loading():
    assert len(MarketingDomain) == 20
    assert len(KnowledgeType) == 11

    layer = MarketingDomainIntelligenceLayer()
    assert layer.count() >= 10

    # Corrected data availability classifications
    assert layer.get_metric_availability("metric.revenue") == DataAvailabilityStatus.SUPPORTED
    assert layer.get_metric_availability("metric.asp") == DataAvailabilityStatus.SUPPORTED
    assert layer.get_metric_availability("metric.roas_proxy") == DataAvailabilityStatus.PARTIALLY_SUPPORTED
    assert layer.get_metric_availability("metric.budget_per_conversion") == DataAvailabilityStatus.PARTIALLY_SUPPORTED
    assert layer.get_metric_availability("metric.conversion_to_reach_ratio") == DataAvailabilityStatus.PARTIALLY_SUPPORTED
    assert layer.get_metric_availability("metric.aov") == DataAvailabilityStatus.UNSUPPORTED
    assert layer.get_metric_availability("metric.true_roi") == DataAvailabilityStatus.UNSUPPORTED
    assert layer.get_metric_availability("metric.ctr") == DataAvailabilityStatus.UNSUPPORTED
    assert layer.get_metric_availability("metric.cpc") == DataAvailabilityStatus.UNSUPPORTED

    # Deterministic formula evaluation & zero denominator
    asp_ok = layer.evaluate_formula("formula.asp", {"revenue": 2000, "units_sold": 10})
    assert asp_ok["ok"] is True and asp_ok["value"] == 200.0
    asp_zero = layer.evaluate_formula("formula.asp", {"revenue": 2000, "units_sold": 0})
    assert asp_zero["ok"] is False and asp_zero["status"] == "zero_denominator"

    # Prerequisites validation
    ok, missing = layer.validate_prerequisites("metric.ctr", {"revenue", "units_sold"})
    assert ok is False and "clicks" in missing

    # Frameworks and decision rules
    assert layer.get_framework("framework.swot") is not None
    assert layer.get_framework("framework.stp") is not None
    assert len(layer.list_rules()) >= 2
    assert layer.list_benchmarks() == []  # No fabricated benchmarks in Phase 1


def test_provenance_quarantine_and_unsourced_benchmark_rejection():
    common = dict(
        knowledge_id="test.llm.1",
        name="LLM Draft",
        domain=MarketingDomain.BRAND_MANAGEMENT,
        category="test",
        description="desc",
        definition="defn",
        source="LLM Draft",
        author_or_organization="Model",
        reliability_level=ReliabilityLevel.VERIFIED_AUTHORITATIVE,
        source_tier=KnowledgeSourceTier.LLM_GENERATED,
        origin_category=KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED,
        verification_status=VerificationStatus.VERIFIED,
    )
    with pytest.raises(ValidationError, match="LLM-generated"):
        ConceptKnowledge(**common)

    with pytest.raises(ValidationError, match="Synthetic project dataset"):
        ConceptKnowledge(
            knowledge_id="test.synth.1",
            name="Synthetic",
            domain=MarketingDomain.MARKETING_ANALYTICS_MEASUREMENT,
            category="test",
            description="desc",
            definition="defn",
            source="init_db.py",
            author_or_organization="Internal",
            reliability_level=ReliabilityLevel.VERIFIED_AUTHORITATIVE,
            source_tier=KnowledgeSourceTier.INTERNAL_PROJECT_DATA,
            origin_category=KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET,
            verification_status=VerificationStatus.VERIFIED,
        )

    with pytest.raises(ValidationError, match="identifiable"):
        BenchmarkKnowledge(
            knowledge_id="bench.fake",
            name="Fake Benchmark",
            domain=MarketingDomain.DIGITAL_SOCIAL_MARKETING,
            category="paid",
            description="desc",
            definition="defn",
            source="unknown",
            author_or_organization="none",
            reliability_level=ReliabilityLevel.UNVERIFIED_DRAFT,
            source_tier=KnowledgeSourceTier.LLM_GENERATED,
            origin_category=KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED,
            verification_status=VerificationStatus.UNVERIFIED,
            metric_definition="CTR",
            industry="Retail",
            market="Vietnam",
            channel="TikTok",
            segment="Gen Z",
            period="2026",
            methodology="Estimated",
            comparability_limitations=["None"],
        )
