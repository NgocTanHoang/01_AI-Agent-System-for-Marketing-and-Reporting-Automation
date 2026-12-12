from __future__ import annotations

import re
import time
from typing import Any

from src.core.knowledge.registry import MarketingDomainIntelligenceLayer
from src.core.knowledge.schemas import (
    BenchmarkKnowledge,
    DecisionRuleKnowledge,
    FormulaKnowledge,
    FrameworkKnowledge,
    KnowledgeItem,
    MethodologyKnowledge,
    MetricKnowledge,
    TerminologyKnowledge,
)
from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
    VerificationStatus,
)
from src.rag.hybrid_retriever import HybridKnowledgeRetriever
from src.rag.schemas import (
    BackendStatus,
    RetrievalHit,
    RetrievalRequest,
    RetrievalResponse,
    RetrievalTrace,
)

_UNVERIFIED_STATUSES = {
    VerificationStatus.UNVERIFIED,
    VerificationStatus.DEPRECATED,
}
_UNVERIFIED_SOURCES = {"unknown", "n/a", "none", "llm", "estimated", ""}


def _is_item_verified(item: KnowledgeItem) -> bool:
    if item.verification_status in _UNVERIFIED_STATUSES:
        return False
    if item.source_tier == KnowledgeSourceTier.LLM_GENERATED:
        return False
    if item.origin_category == KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED:
        return False
    if item.reliability_level == ReliabilityLevel.LLM_GENERATED_UNVERIFIED:
        return False
    return True


def _item_to_hit(
    item: KnowledgeItem,
    *,
    rank: int,
    retrieval_method: str,
    is_verified: bool = True,
) -> RetrievalHit:
    lines = [
        f"{item.name} ({item.knowledge_id})",
        f"Definition: {item.definition}",
        f"Description: {item.description}",
    ]
    if isinstance(item, FormulaKnowledge):
        lines.append(f"Expression: {item.expression} | Units: {item.units} | Grain: {item.calculation_grain}")
    elif isinstance(item, MetricKnowledge):
        lines.append(f"DataAvailability: {item.data_availability.value} | Unit: {item.unit}")
    elif isinstance(item, FrameworkKnowledge):
        lines.append("Steps: " + " -> ".join(item.steps))
    elif isinstance(item, MethodologyKnowledge):
        lines.append("Procedure: " + " -> ".join(item.procedure))
    elif isinstance(item, DecisionRuleKnowledge):
        lines.append(f"Condition: {item.condition} | Action: {item.recommended_action}")
    elif isinstance(item, BenchmarkKnowledge):
        lines.append(
            f"Market: {item.market} | Industry: {item.industry} | Channel: {item.channel} | Period: {item.period} | Range: {item.value_range}"
        )
    if item.limitations:
        lines.append("Limitations: " + "; ".join(item.limitations))

    return RetrievalHit(
        document_id=item.knowledge_id,
        knowledge_id=item.knowledge_id,
        source_id="knowledge_registry",
        chunk_id=f"registry::{item.knowledge_id}::v{item.version}",
        knowledge_type=item.knowledge_type.value,
        domain=item.domain.value,
        category=item.category,
        content="\n".join(lines),
        metadata={
            "knowledge_id": item.knowledge_id,
            "source_id": "knowledge_registry",
            "knowledge_type": item.knowledge_type.value,
            "domain": item.domain.value,
            "category": item.category,
            "source": item.source,
            "source_url": item.source_url or "",
            "version": item.version,
            "reliability_level": item.reliability_level.value,
            "verification_status": item.verification_status.value,
            "source_tier": item.source_tier.value,
            "origin_category": item.origin_category.value,
        },
        final_rank=rank,
        retrieval_method=retrieval_method,
        verification_status=item.verification_status.value,
        reliability_level=item.reliability_level.value,
        is_verified_evidence=is_verified,
    )


class SpecializedKnowledgeRouter:
    """
    Domain- and KnowledgeType-aware router integrating MarketingDomainIntelligenceLayer
    with HybridKnowledgeRetriever across all 11 KnowledgeTypes.
    """

    def __init__(
        self,
        *,
        knowledge_layer: MarketingDomainIntelligenceLayer | None = None,
        hybrid_retriever: HybridKnowledgeRetriever | None = None,
    ) -> None:
        self.knowledge_layer = knowledge_layer or MarketingDomainIntelligenceLayer()
        self.hybrid_retriever = hybrid_retriever

    @staticmethod
    def _has_any_phrase(q: str, phrases: tuple[str, ...]) -> bool:
        for ph in phrases:
            if re.search(rf"(?<!\w){re.escape(ph)}(?!\w)", q):
                return True
        return False

    def classify_intent(self, request: RetrievalRequest) -> tuple[MarketingDomain, list[KnowledgeType], str]:
        domain = (
            request.domains[0]
            if request.domains
            else self.knowledge_layer.classify_query_domain(request.query)
        )
        if request.knowledge_types:
            return domain, list(request.knowledge_types), f"explicit:{request.knowledge_types[0].value.lower()}"

        q = (request.query or "").lower()
        if re.search(r"\bmetric\.[\w_]+\b", q):
            return domain, [KnowledgeType.METRIC], "metric_lookup"
        if not self._has_any_phrase(q, ("formula", "công thức", "cong thuc", "benchmark", "industry average")):
            if self._has_any_phrase(q, ("case study", "tài liệu chiến dịch", "thông số", "tính năng camera")):
                return domain, [KnowledgeType.CASE_STUDY], "case_study_hybrid"
            if self._has_any_phrase(q, ("guideline", "playbook", "cẩm nang")):
                return domain, [KnowledgeType.BEST_PRACTICE, KnowledgeType.CASE_STUDY], "best_practice_hybrid"
            if self._has_any_phrase(q, ("có ý nghĩa gì", "phạm vi và giới hạn", "attribution windows")):
                return domain, [KnowledgeType.TERMINOLOGY, KnowledgeType.CONCEPT], "concept_terminology_lookup"
        if self._has_any_phrase(
            q,
            ("decision rule", "rule", "quy tắc", "quy tac", "reallocation", "caution", "bão hòa", "creative fatigue"),
        ):
            return domain, [KnowledgeType.DECISION_RULE], "decision_rule_lookup"
        if self._has_any_phrase(
            q,
            ("benchmark", "chuẩn ngành", "chuan nganh", "industry average"),
        ):
            return domain, [KnowledgeType.BENCHMARK], "benchmark_lookup"
        if self._has_any_phrase(
            q,
            ("framework", "swot", "stp", "aarrr", "4ps", "4p", "race", "rfm", "khung phân tích", "mô hình"),
        ):
            return domain, [KnowledgeType.FRAMEWORK], "framework_lookup"
        if self._has_any_phrase(
            q,
            ("methodology", "phương pháp luận", "sampling", "research design"),
        ):
            return domain, [KnowledgeType.METHODOLOGY], "methodology_lookup"
        if self._has_any_phrase(
            q,
            (
                "what is",
                "là gì",
                "la gi",
                "define",
                "định nghĩa",
                "terminology",
                "concept",
                "khái niệm",
                "difference between",
                "distinction",
                "khác nhau",
                "phân biệt",
                "synthetic data provenance",
                "phạm vi và giới hạn",
                "vs",
            ),
        ) and not self._has_any_phrase(q, ("formula", "công thức", "cong thuc")):
            return domain, [KnowledgeType.TERMINOLOGY, KnowledgeType.CONCEPT], "concept_terminology_lookup"
        if self._has_any_phrase(
            q,
            ("formula", "công thức", "cong thuc", "calculate", "compute", "tính toán", "expression"),
        ):
            # If explicitly asking to calculate an unsupported/supported KPI without "formula"/"công thức", treat as METRIC if metric term present
            if not self._has_any_phrase(q, ("formula", "công thức", "cong thuc", "expression")) and self._has_any_phrase(
                q, ("ctr", "cpc", "cpa", "cac", "roas", "roi", "net profit", "lợi nhuận ròng", "cogs")
            ):
                return domain, [KnowledgeType.METRIC], "metric_lookup"
            return domain, [KnowledgeType.FORMULA], "formula_lookup"
        if self._has_any_phrase(
            q,
            ("asp", "aov", "ctr", "cpc", "roas", "roi", "metric", "metrics", "kpi", "chỉ số", "chi so"),
        ):
            return domain, [KnowledgeType.METRIC], "metric_lookup"
        if self._has_any_phrase(q, ("principle", "nguyên lý", "nguyen ly", "nguyên tắc", "xu hướng", "trend", "trends")):
            return domain, [KnowledgeType.PRINCIPLE], "principle_hybrid"
        if self._has_any_phrase(
            q,
            (
                "case study",
                "tình huống",
                "campaign",
                "chiến dịch",
                "chien dich",
                "sales",
                "bán hàng",
                "doanh thu",
                "kol",
                "review",
                "đánh giá",
                "báo cáo",
                "report",
                "s26",
                "iphone",
            ),
        ):
            return domain, [KnowledgeType.CASE_STUDY], "case_study_hybrid"
        return domain, [KnowledgeType.BEST_PRACTICE], "best_practice_hybrid"

    def _exact_registry_matches(
        self,
        query: str,
        allowed_types: set[KnowledgeType],
    ) -> tuple[list[KnowledgeItem], list[KnowledgeItem]]:
        q_lower = (query or "").lower()
        eligible = [item for item in self.knowledge_layer.filter() if item.knowledge_type in allowed_types]
        named_frameworks = [
            item for item in eligible if isinstance(item, FrameworkKnowledge)
            and (acronym := re.match(r"[A-Z][A-Z0-9]{1,7}\b", item.name))
            and self._has_any_phrase(q_lower, (acronym.group().lower(),))
        ]
        verified: list[KnowledgeItem] = []
        unverified: list[KnowledgeItem] = []
        for item in named_frameworks or eligible:
            candidates = [item.knowledge_id.lower(), item.name.lower()]
            short_id = item.knowledge_id.split(".")[-1].lower()
            if isinstance(item, TerminologyKnowledge):
                candidates.extend(alias.lower() for alias in item.aliases)
            if isinstance(item, FormulaKnowledge) and item.deterministic_metric_key:
                candidates.append(item.deterministic_metric_key.lower())
            candidates.extend(re.findall(r"\b[\w-]+\.(?:db|sqlite3?)\b", item.source.lower()))

            # Match by explicit token/phrase overlap in query
            matched = bool(named_frameworks) or self._has_any_phrase(q_lower, tuple(cand for cand in candidates if len(cand) >= 3))
            if not matched and len(short_id) >= 3:
                matched = bool(re.search(rf"(?<!\w){re.escape(short_id)}(?!\w)", q_lower))
            if not matched:
                # Token overlap for short metric/formula queries
                q_tokens = {tok.strip("().,:?!") for tok in q_lower.split()}
                name_tokens = {tok.strip("().,:") for tok in item.name.lower().split() if len(tok) >= 3}
                if len(q_tokens & name_tokens) >= 2:
                    matched = True
            if matched:
                if _is_item_verified(item):
                    verified.append(item)
                else:
                    unverified.append(item)
        return verified, unverified

    @staticmethod
    def _validate_benchmark_metadata(item: BenchmarkKnowledge, context: dict[str, str]) -> tuple[bool, str]:
        required_fields = (
            item.source,
            item.market,
            item.industry,
            item.channel,
            item.period,
            item.metric_definition,
        )
        if any(not str(val or "").strip() for val in required_fields) or not item.comparability_limitations:
            return False, f"Benchmark '{item.knowledge_id}' rejected: incomplete provenance metadata."
        if item.source.strip().lower() in _UNVERIFIED_SOURCES:
            return False, f"Benchmark '{item.knowledge_id}' rejected: unsourced/fabricated source."
        for key in ("market", "industry", "channel", "period"):
            expected = (context.get(key) or "").strip().lower()
            actual = str(getattr(item, key, "") or "").strip().lower()
            if expected and expected != actual:
                return False, f"Benchmark '{item.knowledge_id}' mismatch on {key} (expected '{expected}', got '{actual}')."
        return True, "ok"

    def _run_hybrid(
        self,
        request: RetrievalRequest,
        *,
        knowledge_types: list[KnowledgeType],
        domains: list[MarketingDomain] | None = None,
    ) -> RetrievalResponse:
        if self.hybrid_retriever is None:
            return RetrievalResponse(
                query=request.query,
                retrieval_mode=request.retrieval_mode or "hybrid",
                warnings=["HybridKnowledgeRetriever is not configured; returning registry-only results."],
                degraded=True,
            )
        scoped = request.model_copy(
            update={
                "knowledge_types": knowledge_types,
                "domains": domains if domains is not None else request.domains,
            }
        )
        return self.hybrid_retriever.retrieve(scoped)

    def _build_registry_response(
        self,
        *,
        request: RetrievalRequest,
        classification: str,
        selected_types: list[KnowledgeType],
        domain: MarketingDomain,
        verified_items: list[KnowledgeItem],
        unverified_items: list[KnowledgeItem],
        method_name: str,
        routing_notes: list[str],
        warnings: list[str],
        deterministic_tool_hint: dict[str, Any] | None = None,
        t0: float,
    ) -> RetrievalResponse:
        top_k = request.top_k or 5
        hits = [
            _item_to_hit(item, rank=idx, retrieval_method=method_name, is_verified=True)
            for idx, item in enumerate(verified_items[:top_k], start=1)
        ]
        admin_hits = (
            [
                _item_to_hit(item, rank=idx, retrieval_method=f"{method_name}_unverified_admin", is_verified=False)
                for idx, item in enumerate(unverified_items[:top_k], start=1)
            ]
            if request.include_unverified_admin
            else []
        )
        duration_ms = round((time.perf_counter() - t0) * 1000, 3)
        reg_status = BackendStatus(name="registry", status="ok", candidate_count=len(hits), latency_ms=duration_ms)
        trace = RetrievalTrace(
            query_classification=classification,
            selected_knowledge_types=[kt.value for kt in selected_types],
            selected_domains=[domain.value],
            candidate_counts={"registry": len(verified_items)},
            applied_filters=dict(request.filters or {}),
            final_result_ids=[h.chunk_id for h in hits],
            execution_duration_ms=duration_ms,
            routing_notes=routing_notes,
        )
        return RetrievalResponse(
            query=request.query,
            retrieval_mode=request.retrieval_mode or "hybrid",
            results=hits,
            unverified_admin_results=admin_hits,
            total_results=len(hits),
            applied_filters=dict(request.filters or {}),
            retrieval_trace=trace,
            backend_status={"registry": reg_status},
            warnings=warnings,
            degraded=False,
            deterministic_tool_hint=deterministic_tool_hint,
        )

    def retrieve(self, request: RetrievalRequest) -> RetrievalResponse:
        t0 = time.perf_counter()
        domain, selected_types, classification = self.classify_intent(request)
        primary_type = selected_types[0]
        routing_notes: list[str] = []
        warnings: list[str] = []

        # 1. FORMULA & METRIC -> Deterministic Registry only (NEVER vector similarity fallback)
        if primary_type in {KnowledgeType.FORMULA, KnowledgeType.METRIC}:
            verified, unverified = self._exact_registry_matches(request.query, {primary_type})
            if not verified:
                verified = [
                    item
                    for item in self.knowledge_layer.filter(knowledge_type=primary_type)
                    if _is_item_verified(item)
                ]
                routing_notes.append(f"No exact name match; returned verified {primary_type.value} catalog from Registry without vector guessing.")
            tool_hint = (
                {
                    "tool": "evaluate_formula",
                    "formula_ids": [item.knowledge_id for item in verified if isinstance(item, FormulaKnowledge)],
                    "requires_deterministic_execution": True,
                }
                if primary_type == KnowledgeType.FORMULA
                else {
                    "tool": "compute_metrics",
                    "metric_ids": [item.knowledge_id for item in verified if isinstance(item, MetricKnowledge)],
                    "requires_deterministic_execution": True,
                }
            )
            return self._build_registry_response(
                request=request,
                classification=classification,
                selected_types=selected_types,
                domain=domain,
                verified_items=verified,
                unverified_items=unverified,
                method_name=f"registry_{primary_type.value.lower()}",
                routing_notes=routing_notes,
                warnings=warnings,
                deterministic_tool_hint=tool_hint,
                t0=t0,
            )

        # 2. DECISION_RULE -> Decision Rule Registry
        if primary_type == KnowledgeType.DECISION_RULE:
            verified, unverified = self._exact_registry_matches(request.query, {KnowledgeType.DECISION_RULE})
            if not verified:
                verified = [r for r in self.knowledge_layer.list_rules() if _is_item_verified(r)]
            return self._build_registry_response(
                request=request,
                classification=classification,
                selected_types=selected_types,
                domain=domain,
                verified_items=verified,
                unverified_items=unverified,
                method_name="registry_decision_rule",
                routing_notes=["Retrieved verified decision rules from DecisionRulesRegistry."],
                warnings=warnings,
                t0=t0,
            )

        # 3. FRAMEWORK & METHODOLOGY -> Registry + Applicability & Prerequisite validation
        if primary_type in {KnowledgeType.FRAMEWORK, KnowledgeType.METHODOLOGY}:
            if request.is_simple_lookup:
                warnings.append("Simple KPI lookup detected: frameworks/methodologies omitted to prevent mechanical application.")
                return self._build_registry_response(
                    request=request,
                    classification=classification,
                    selected_types=selected_types,
                    domain=domain,
                    verified_items=[],
                    unverified_items=[],
                    method_name=f"registry_{primary_type.value.lower()}_omitted",
                    routing_notes=["Anti-mechanical check omitted framework/methodology for simple KPI lookup."],
                    warnings=warnings,
                    t0=t0,
                )
            matched_v, matched_u = self._exact_registry_matches(request.query, {primary_type})
            if not matched_v and request.available_data_fields is None and not matched_u:
                matched_v = [
                    item
                    for item in self.knowledge_layer.filter(knowledge_type=primary_type)
                    if _is_item_verified(item)
                ]
            applicable_v: list[KnowledgeItem] = []
            for item in matched_v:
                if request.available_data_fields is not None and item.prerequisites:
                    # Check if any domain-data prerequisite is explicitly missing when structured field names are supplied
                    missing_req = [
                        req for req in item.prerequisites
                        if req.isidentifier() and req not in request.available_data_fields
                    ]
                    if missing_req:
                        warnings.append(f"{item.knowledge_id} omitted: missing prerequisites {missing_req}.")
                        continue
                applicable_v.append(item)
            return self._build_registry_response(
                request=request,
                classification=classification,
                selected_types=selected_types,
                domain=domain,
                verified_items=applicable_v,
                unverified_items=matched_u,
                method_name=f"registry_{primary_type.value.lower()}",
                routing_notes=[f"Validated applicability/prerequisites for {len(applicable_v)} {primary_type.value} items."],
                warnings=warnings,
                t0=t0,
            )

        # 4. BENCHMARK -> Strict metadata completeness & comparability validation
        if primary_type == KnowledgeType.BENCHMARK:
            all_benchmarks = self.knowledge_layer.list_benchmarks()
            verified_b: list[KnowledgeItem] = []
            unverified_b: list[KnowledgeItem] = []
            for bm in all_benchmarks:
                if not _is_item_verified(bm):
                    unverified_b.append(bm)
                    continue
                ok, reason = self._validate_benchmark_metadata(bm, request.benchmark_context)
                if ok:
                    verified_b.append(bm)
                else:
                    warnings.append(reason)
            if not verified_b:
                warnings.append("No verified, metadata-complete benchmarks matched; refusing unsupported benchmark comparison.")
            return self._build_registry_response(
                request=request,
                classification=classification,
                selected_types=selected_types,
                domain=domain,
                verified_items=verified_b,
                unverified_items=unverified_b,
                method_name="strict_benchmark_filter",
                routing_notes=["Applied strict BenchmarkRegistry metadata completeness and comparability check."],
                warnings=warnings,
                t0=t0,
            )

        # 5. CONCEPT & TERMINOLOGY -> Exact/alias registry lookup -> Hybrid fallback
        if primary_type in {KnowledgeType.CONCEPT, KnowledgeType.TERMINOLOGY}:
            verified_c, unverified_c = self._exact_registry_matches(
                request.query, {KnowledgeType.CONCEPT, KnowledgeType.TERMINOLOGY}
            )
            if verified_c:
                return self._build_registry_response(
                    request=request,
                    classification=classification,
                    selected_types=selected_types,
                    domain=domain,
                    verified_items=verified_c,
                    unverified_items=unverified_c,
                    method_name="registry_exact_lookup",
                    routing_notes=["Exact/alias match found in MarketingKnowledgeModule."],
                    warnings=warnings,
                    t0=t0,
                )
            hybrid_resp = self._run_hybrid(request, knowledge_types=selected_types, domains=request.domains or None)
            hybrid_resp.retrieval_trace.query_classification = classification
            hybrid_resp.retrieval_trace.routing_notes.append("No exact registry hit; fell back to Hybrid RRF.")
            return hybrid_resp

        # 6. PRINCIPLE, CASE_STUDY, BEST_PRACTICE -> Hybrid RRF
        hybrid_types = (
            [KnowledgeType.BEST_PRACTICE, KnowledgeType.CASE_STUDY, KnowledgeType.PRINCIPLE]
            if classification == "best_practice_hybrid"
            else selected_types
        )
        hybrid_resp = self._run_hybrid(request, knowledge_types=hybrid_types, domains=request.domains or None)
        hybrid_resp.retrieval_trace.query_classification = classification
        hybrid_resp.retrieval_trace.selected_knowledge_types = [kt.value for kt in selected_types]
        hybrid_resp.retrieval_trace.routing_notes.append(f"Routed {primary_type.value} to HybridKnowledgeRetriever.")
        return hybrid_resp
