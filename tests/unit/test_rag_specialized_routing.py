from __future__ import annotations

import pytest

from src.core.knowledge import (
    BenchmarkKnowledge,
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    MarketingDomainIntelligenceLayer,
    MethodologyKnowledge,
    PrincipleKnowledge,
    ReliabilityLevel,
    VerificationStatus,
)
from src.rag.bm25 import BM25OkapiIndex
from src.rag.domain_router import SpecializedKnowledgeRouter
from src.rag.hybrid_retriever import HybridKnowledgeRetriever
from src.rag.schemas import RetrievalRequest


def _build_router_with_hybrid():
    layer = MarketingDomainIntelligenceLayer()
    # Add temporary in-memory items for PRINCIPLE, METHODOLOGY, BENCHMARK (no disk mutation)
    layer._items["principle.test_focus"] = PrincipleKnowledge(
        knowledge_id="principle.test_focus",
        name="Channel Focus Principle",
        domain=MarketingDomain.MARKETING_STRATEGY_PLANNING,
        category="strategy",
        description="Concentrate budget on validated channels before broad expansion.",
        definition="Avoid diluting budget across low-converting channels.",
        source="Marketing Strategy Standard",
        author_or_organization="Domain Layer",
        reliability_level=ReliabilityLevel.PEER_REVIEWED_OR_ESTABLISHED,
        source_tier=KnowledgeSourceTier.ACADEMIC_EDUCATIONAL,
        origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE,
        verification_status=VerificationStatus.VERIFIED,
    )
    layer._items["method.test_ab"] = MethodologyKnowledge(
        knowledge_id="method.test_ab",
        name="Controlled Channel Lift Test",
        domain=MarketingDomain.MARKETING_RESEARCH_METHODOLOGY,
        category="experimentation",
        description="Measure incremental campaign lift.",
        definition="Split audience into holdout and exposed cells.",
        prerequisites=["randomization_unit"],
        source="Experimental Marketing",
        author_or_organization="Domain Layer",
        reliability_level=ReliabilityLevel.PEER_REVIEWED_OR_ESTABLISHED,
        source_tier=KnowledgeSourceTier.ACADEMIC_EDUCATIONAL,
        origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE,
        verification_status=VerificationStatus.VERIFIED,
        research_objective="Measure incremental lift",
        research_design="RCT",
        sampling_method="Stratified",
        procedure=["Define cells", "Run test", "Measure lift"],
        analysis_method="Difference-in-differences",
    )
    layer._items["bench.test_tiktok"] = BenchmarkKnowledge(
        knowledge_id="bench.test_tiktok",
        name="Vietnam Retail TikTok Conversion Benchmark",
        domain=MarketingDomain.ADVERTISING_PROMOTION,
        category="benchmark",
        description="Verified benchmark example for routing test.",
        definition="Reference conversion-to-reach range.",
        source="Verified Retail Study 2026",
        author_or_organization="Research Org",
        reliability_level=ReliabilityLevel.INDUSTRY_EMPIRICAL,
        source_tier=KnowledgeSourceTier.GOVERNMENT_INDUSTRY_RESEARCH,
        origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE,
        verification_status=VerificationStatus.VERIFIED,
        metric_definition="conversions / reach",
        industry="Smartphone Retail",
        market="Vietnam",
        channel="TikTok",
        segment="Gen Z",
        period="2026-Q1",
        methodology="Audited panel",
        comparability_limitations=["Panel excludes offline walk-ins"],
        value_range="0.2% - 0.5%",
    )

    bm25 = BM25OkapiIndex().build(
        [
            {
                "chunk_id": "bm_case_1",
                "text": "Case study: TikTok Galaxy S26 campaign delivered strong conversion-to-reach efficiency.",
                "metadata": {
                    "knowledge_id": "case.s26",
                    "source_id": "s_case",
                    "chunk_id": "bm_case_1",
                    "knowledge_type": "CASE_STUDY",
                    "domain": "advertising_promotion",
                    "verification_status": "verified",
                    "reliability_level": "INTERNAL_OPERATIONAL",
                    "source_tier": "INTERNAL_PROJECT_DATA",
                    "origin_category": "INTERNAL_SYNTHETIC_DATASET",
                },
            },
            {
                "chunk_id": "bm_bp_1",
                "text": "Best practice: use creator storytelling and trade-in CTA on TikTok.",
                "metadata": {
                    "knowledge_id": "bp.tiktok",
                    "source_id": "s_bp",
                    "chunk_id": "bm_bp_1",
                    "knowledge_type": "BEST_PRACTICE",
                    "domain": "content_marketing",
                    "verification_status": "verified",
                    "reliability_level": "INTERNAL_OPERATIONAL",
                    "source_tier": "INTERNAL_PROJECT_DATA",
                    "origin_category": "INTERNAL_SYNTHETIC_DATASET",
                },
            },
            {
                "chunk_id": "bm_prin_1",
                "text": "Principle: concentrate budget on validated converting channels first.",
                "metadata": {
                    "knowledge_id": "principle.test_focus",
                    "source_id": "s_prin",
                    "chunk_id": "bm_prin_1",
                    "knowledge_type": "PRINCIPLE",
                    "domain": "marketing_strategy_planning",
                    "verification_status": "verified",
                    "reliability_level": "PEER_REVIEWED_OR_ESTABLISHED",
                    "source_tier": "ACADEMIC_EDUCATIONAL",
                    "origin_category": "ESTABLISHED_DOMAIN_KNOWLEDGE",
                },
            },
        ]
    )
    hybrid = HybridKnowledgeRetriever(dense_retriever=None, bm25_index=bm25)
    return SpecializedKnowledgeRouter(knowledge_layer=layer, hybrid_retriever=hybrid)


def test_specialized_router_handles_all_11_knowledge_types():
    router = _build_router_with_hybrid()

    # 1. FORMULA -> FormulaRegistry + deterministic tool hint, NO vector fallback
    res_f = router.retrieve(RetrievalRequest(query="formula for ASP", knowledge_types=[KnowledgeType.FORMULA]))
    assert res_f.results and res_f.results[0].retrieval_method == "registry_formula"
    assert res_f.deterministic_tool_hint["tool"] == "evaluate_formula"

    # 2. METRIC -> MetricsRegistry + deterministic tool hint
    res_m = router.retrieve(RetrievalRequest(query="metric AOV availability", knowledge_types=[KnowledgeType.METRIC]))
    assert res_m.results and res_m.results[0].retrieval_method == "registry_metric"
    assert res_m.deterministic_tool_hint["tool"] == "compute_metrics"

    # 3. DECISION_RULE -> DecisionRuleRegistry
    res_dr = router.retrieve(RetrievalRequest(query="budget reallocation rule", knowledge_types=[KnowledgeType.DECISION_RULE]))
    assert res_dr.results and res_dr.results[0].retrieval_method == "registry_decision_rule"

    # 4. FRAMEWORK -> omitted when simple lookup, included when strategic
    res_fw_omit = router.retrieve(
        RetrievalRequest(query="SWOT", knowledge_types=[KnowledgeType.FRAMEWORK], is_simple_lookup=True)
    )
    assert res_fw_omit.results == []
    assert any("omitted" in w.lower() for w in res_fw_omit.warnings)

    res_fw_ok = router.retrieve(RetrievalRequest(query="SWOT analysis", knowledge_types=[KnowledgeType.FRAMEWORK]))
    assert any(h.knowledge_id == "framework.swot" for h in res_fw_ok.results)

    # 5. METHODOLOGY -> prerequisite validation
    res_meth_missing = router.retrieve(
        RetrievalRequest(
            query="Controlled Channel Lift Test",
            knowledge_types=[KnowledgeType.METHODOLOGY],
            available_data_fields={"revenue"},
        )
    )
    assert res_meth_missing.results == []
    assert any("missing prerequisites" in w for w in res_meth_missing.warnings)

    res_meth_ok = router.retrieve(
        RetrievalRequest(
            query="Controlled Channel Lift Test",
            knowledge_types=[KnowledgeType.METHODOLOGY],
            available_data_fields={"randomization_unit"},
        )
    )
    assert len(res_meth_ok.results) == 1

    # 6. CONCEPT & 7. TERMINOLOGY -> exact/alias registry lookup
    res_term = router.retrieve(RetrievalRequest(query="ASP vs AOV", knowledge_types=[KnowledgeType.TERMINOLOGY]))
    assert res_term.results and res_term.results[0].retrieval_method == "registry_exact_lookup"

    res_conc = router.retrieve(RetrievalRequest(query="Synthetic SQLite Dataset Scope", knowledge_types=[KnowledgeType.CONCEPT]))
    assert res_conc.results and res_conc.results[0].retrieval_method == "registry_exact_lookup"

    # 8. BENCHMARK -> strict metadata filter
    res_bm_ok = router.retrieve(
        RetrievalRequest(
            query="TikTok benchmark",
            knowledge_types=[KnowledgeType.BENCHMARK],
            benchmark_context={"market": "Vietnam", "channel": "TikTok"},
        )
    )
    assert len(res_bm_ok.results) == 1

    res_bm_mismatch = router.retrieve(
        RetrievalRequest(
            query="TikTok benchmark",
            knowledge_types=[KnowledgeType.BENCHMARK],
            benchmark_context={"market": "USA", "channel": "TikTok"},
        )
    )
    assert res_bm_mismatch.results == []
    assert res_bm_mismatch.warnings

    # 9. PRINCIPLE, 10. CASE_STUDY, 11. BEST_PRACTICE -> Hybrid
    res_p = router.retrieve(RetrievalRequest(query="budget validated channels", knowledge_types=[KnowledgeType.PRINCIPLE]))
    assert res_p.results and res_p.results[0].chunk_id == "bm_prin_1"

    res_cs = router.retrieve(RetrievalRequest(query="Galaxy S26 campaign", knowledge_types=[KnowledgeType.CASE_STUDY]))
    assert res_cs.results and res_cs.results[0].chunk_id == "bm_case_1"

    res_bp = router.retrieve(RetrievalRequest(query="creator storytelling TikTok", knowledge_types=[KnowledgeType.BEST_PRACTICE]))
    assert res_bp.results and res_bp.results[0].chunk_id == "bm_bp_1"
