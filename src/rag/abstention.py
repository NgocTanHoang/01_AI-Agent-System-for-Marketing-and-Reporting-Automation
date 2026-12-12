from __future__ import annotations

from datetime import datetime, timezone
import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from src.core.knowledge.registry import MarketingDomainIntelligenceLayer
from src.core.knowledge.taxonomy import DataAvailabilityStatus, KnowledgeType
from src.rag.bm25 import DualTokenizer
from src.rag.citations import CitationValidationSummary
from src.rag.schemas import RetrievalHit, RetrievalResponse


class AbstentionStatus(str, Enum):
    SUFFICIENT_EVIDENCE = "SUFFICIENT_EVIDENCE"
    PARTIAL_EVIDENCE = "PARTIAL_EVIDENCE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    UNSUPPORTED_BY_DATA = "UNSUPPORTED_BY_DATA"
    REQUIRES_EXTERNAL_DATA = "REQUIRES_EXTERNAL_DATA"
    INVALID_EVIDENCE = "INVALID_EVIDENCE"


class AbstentionDecision(BaseModel):
    status: AbstentionStatus
    can_answer: bool
    reason_codes: list[str] = Field(default_factory=list)
    evidence_count: int = 0
    independent_source_count: int = 0
    coverage: float = 0.0
    missing_information: list[str] = Field(default_factory=list)
    conflicting_evidence: list[dict[str, Any]] = Field(default_factory=list)
    recommended_next_action: str = ""


class AbstentionEvaluator:
    """
    Multi-signal evidence sufficiency & abstention evaluator.
    Combines DataAvailabilityStatus, benchmark/provenance completeness,
    citation validation, source diversity, claim coverage, and contradiction detection.
    """

    _UNSUPPORTED_METRIC_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("metric.aov", re.compile(r"\b(?:aov|average\s+order\s+value)\b|giá trị đơn hàng", re.IGNORECASE)),
        ("metric.ctr", re.compile(r"\b(?:ctr|click[- ]through(?:\s+rate)?)\b", re.IGNORECASE)),
        ("metric.cpc", re.compile(r"\b(?:cpc|cost\s+per\s+click)\b", re.IGNORECASE)),
        (
            "metric.actual_cpa",
            re.compile(
                r"\b(?:actual\s+cpa|verified\s+cpa|cpa|cac|customer\s+acquisition\s+cost)\b|chi phí thu hút khách hàng",
                re.IGNORECASE,
            ),
        ),
        (
            "metric.true_profit",
            re.compile(
                r"\b(?:true\s+profit|net\s+profit|verified\s+profit|actual\s+profit|gross\s+margin|profit\s+margin|cogs)\b|lợi nhuận ròng|lợi nhuận thực|giá vốn",
                re.IGNORECASE,
            ),
        ),
        ("metric.true_roi", re.compile(r"\b(?:true\s+roi|verified\s+roi|actual\s+roi)\b", re.IGNORECASE)),
    )
    _METRIC_DEFINITION_EXEMPT_RE = re.compile(
        r"\b(?:formula|expression|definition|define|explain|distinction|difference\s+between|rule|decision\s+rule|benchmark|why\s+must)\b"
        r"|công\s+thức|định\s+nghĩa|giải\s+thích|phân\s+biệt|so\s+sánh\s+công\s+thức|quy\s+tắc|chuẩn\s+ngành",
        re.IGNORECASE,
    )
    _METRIC_COMPUTE_RE = re.compile(
        r"\b(?:calculate|compute|exact|measure)\b|tính\s+chính\s+xác|tính\s+(?:ctr|cpc|cpa|cac|aov|lợi\s+nhuận)",
        re.IGNORECASE,
    )
    _ROAS_UNSUPPORTED_RE = re.compile(
        r"\b(?:verified\s+roas|actual\s+roas|multi[- ]touch\s+(?:attribution\s+)?roas|attributed\s+roas\s+with\s+actual\s+spend)\b",
        re.IGNORECASE,
    )
    _ROAS_DEFINITION_RE = re.compile(
        r"\b(?:what\s+is\s+the\s+definition\s+of\s+roas|define\s+roas|explain\s+roas)\b|định\s+nghĩa\s+roas",
        re.IGNORECASE,
    )
    _ROAS_COMPUTE_RE = re.compile(r"\b(?:calculate|compute|measure|actual|verified|attributed)\b|tính\s+roas", re.IGNORECASE)
    _ROAS_PLAIN_RE = re.compile(r"\broas\b", re.IGNORECASE)
    _SUPPORTED_OR_PROXY_TERMS = (
        "asp",
        "revenue",
        "doanh thu",
        "units",
        "budget_per_conversion",
        "revenue_minus_budget_proxy",
        "conversion_to_reach_ratio",
        "roas_proxy",
        "tiktok",
        "brand",
    )
    _EXTERNAL_DATA_TERMS = (
        "pestel", "porter", "five forces", "market share", "thị phần", "tam/sam/som", "industry average",
        "tax filing", "customs tariff", "tariff rate", "hạn nộp thuế", "thuế nhập khẩu",
    )
    _POSITIVE_POLARITY = {"increase", "increased", "higher", "grow", "growth", "scale", "recommend", "tăng", "hiệu quả", "nên"}
    _NEGATIVE_POLARITY = {"decrease", "decreased", "lower", "decline", "drop", "avoid", "stop", "giảm", "không nên", "suy giảm"}
    _NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?")
    _QUARTER_RE = re.compile(r"\b(q[1-4])\s*[-_/]?\s*(20\d{2})\b", re.IGNORECASE)
    _YEAR_MONTH_RE = re.compile(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])\b")
    _YEAR_RE = re.compile(r"\b(20\d{2})\b")
    _ALPHANUM_CODE_RE = re.compile(r"\b([A-Z][A-Z0-9_]{3,})\b")
    _FUTURE_MODEL_RE = re.compile(r"\b(?:galaxy\s+)?s(2[7-9]|3\d)\b|\biphone\s+(1[8-9]|2\d)\b", re.IGNORECASE)
    _HARMLESS_CODES = frozenset({"200MP", "160HZ", "45W", "100X", "3500NITS", "B2B", "B2C"})
    _STOPWORDS = frozenset(
        {
            "what", "which", "that", "this", "from", "into", "with", "about", "there", "their",
            "does", "were", "have", "been", "when", "where", "should", "could", "would",
            "cua", "nhung", "trong", "cho", "voi", "nhu", "nao", "bao", "nhieu", "khi",
            "duoc", "khong", "hoac", "tren", "theo", "tai", "nham", "giup", "phai", "con",
            "lam", "sao", "diem", "phan", "tich", "bao", "cao", "cac",
        }
    )
    _MARKET_TERMS = (
        "vietnam",
        "vn",
        "us",
        "usa",
        "uk",
        "eu",
        "apac",
        "north",
        "south",
        "central",
        "highlands",
        "mekong delta",
        "đông nam bộ",
        "đồng bằng sông hồng",
        "bắc trung bộ và duyên hải miền trung",
        "đồng bằng sông cửu long",
        "trung du và miền núi phía bắc",
        "tây nguyên",
        "hanoi",
        "hcmc",
    )
    _CHANNEL_TERMS = ("tiktok", "facebook", "meta", "youtube", "instagram", "google", "shopee", "lazada", "email", "zalo")
    _METRIC_DEF_TERMS: dict[str, str] = {
        "aov": "aov",
        "average order value": "aov",
        "asp": "asp",
        "average selling price": "asp",
        "roas proxy": "roas_proxy",
        "roas": "roas",
        "true roi": "true_roi",
        "roi proxy": "roi_proxy",
        "true profit": "true_profit",
        "net profit": "true_profit",
        "revenue minus budget": "revenue_minus_budget_proxy",
        "actual cpa": "actual_cpa",
        "cpa": "cpa",
        "cac": "cac",
        "budget per conversion": "budget_per_conversion",
        "ctr": "ctr",
        "cpc": "cpc",
        "conversion to reach": "conversion_to_reach_ratio",
    }
    _METHODOLOGY_TERMS: dict[str, str] = {
        "last-click": "last_click",
        "last click": "last_click",
        "first-click": "first_click",
        "first click": "first_click",
        "multi-touch": "multi_touch",
        "single-touch": "single_touch",
        "linear attribution": "linear_attribution",
        "view-through": "view_through",
        "click-through": "click_through",
        "7-day": "window_7d",
        "14-day": "window_14d",
        "28-day": "window_28d",
        "30-day": "window_30d",
        "unique conversions": "unique_conversions",
        "all conversions": "all_conversions",
        "click-based": "click_based",
        "reach-based": "reach_based",
    }

    def __init__(self, knowledge_layer: MarketingDomainIntelligenceLayer | None = None) -> None:
        self.knowledge_layer = knowledge_layer or MarketingDomainIntelligenceLayer()

    @staticmethod
    def _has_complete_provenance(hit: RetrievalHit) -> bool:
        meta = hit.metadata or {}
        has_id = bool(hit.knowledge_id or meta.get("knowledge_id") or hit.source_id or meta.get("source_id"))
        has_ver = bool(hit.verification_status or meta.get("verification_status"))
        has_source = bool(meta.get("source") or hit.source_id)
        return has_id and has_ver and has_source

    @classmethod
    def _extract_conflict_context(cls, hit: RetrievalHit) -> dict[str, set[str]]:
        text_lower = (hit.content or "").lower()
        meta = hit.metadata or {}

        periods: set[str] = set()
        if meta.get("period"):
            periods.add(str(meta["period"]).strip().lower())
        for q, yr in cls._QUARTER_RE.findall(text_lower):
            periods.add(f"{q.lower()}_{yr}")
        for yr, mo in cls._YEAR_MONTH_RE.findall(text_lower):
            periods.add(f"{yr}-{int(mo):02d}")
        if not periods:
            for yr in cls._YEAR_RE.findall(text_lower):
                periods.add(yr)

        markets: set[str] = set()
        for key in ("market", "region"):
            if meta.get(key):
                markets.add(str(meta[key]).strip().lower())
        for m in cls._MARKET_TERMS:
            if re.search(rf"\b{re.escape(m)}\b", text_lower):
                markets.add(m)

        channels: set[str] = set()
        if meta.get("channel"):
            channels.add(str(meta["channel"]).strip().lower())
        for ch in cls._CHANNEL_TERMS:
            if re.search(rf"\b{re.escape(ch)}\b", text_lower):
                channels.add(ch)

        metrics: set[str] = set()
        if meta.get("metric_definition"):
            metrics.add(str(meta["metric_definition"]).strip().lower())
        for term, canonical in cls._METRIC_DEF_TERMS.items():
            if re.search(rf"\b{re.escape(term)}\b", text_lower):
                metrics.add(canonical)

        methodologies: set[str] = set()
        for key in ("measurement_methodology", "methodology", "attribution_model", "attribution_window"):
            if meta.get(key):
                methodologies.add(str(meta[key]).strip().lower())
        for term, canonical in cls._METHODOLOGY_TERMS.items():
            if re.search(rf"\b{re.escape(term)}\b", text_lower):
                methodologies.add(canonical)

        return {
            "periods": periods,
            "markets": markets,
            "channels": channels,
            "metrics": metrics,
            "methodologies": methodologies,
        }

    @classmethod
    def _detect_conflicts(cls, hits: list[RetrievalHit]) -> list[dict[str, Any]]:
        """Detect direct polarity or numeric conflicts across distinct sources within compatible scope/period."""
        if len(hits) < 2:
            return []
        conflicts: list[dict[str, Any]] = []
        contexts = [cls._extract_conflict_context(h) for h in hits]
        for i in range(len(hits)):
            for j in range(i + 1, len(hits)):
                h1, h2 = hits[i], hits[j]
                if h1.source_id and h2.source_id and h1.source_id == h2.source_id:
                    continue

                ctx1, ctx2 = contexts[i], contexts[j]
                if ctx1["periods"] and ctx2["periods"] and ctx1["periods"].isdisjoint(ctx2["periods"]):
                    continue
                if ctx1["markets"] and ctx2["markets"] and ctx1["markets"].isdisjoint(ctx2["markets"]):
                    continue
                if ctx1["channels"] and ctx2["channels"] and ctx1["channels"].isdisjoint(ctx2["channels"]):
                    continue
                if ctx1["metrics"] and ctx2["metrics"] and ctx1["metrics"].isdisjoint(ctx2["metrics"]):
                    continue
                if ctx1["methodologies"] and ctx2["methodologies"] and ctx1["methodologies"].isdisjoint(ctx2["methodologies"]):
                    continue

                t1 = set(DualTokenizer.tokenize_normalized(h1.content))
                t2 = set(DualTokenizer.tokenize_normalized(h2.content))
                shared = {tok for tok in (t1 & t2) if len(tok) >= 4}
                if len(shared) < 2:
                    continue

                pos1, neg1 = bool(t1 & cls._POSITIVE_POLARITY), bool(t1 & cls._NEGATIVE_POLARITY)
                pos2, neg2 = bool(t2 & cls._POSITIVE_POLARITY), bool(t2 & cls._NEGATIVE_POLARITY)
                polarity_conflict = (pos1 and neg2 and not neg1) or (neg1 and pos2 and not pos1)

                years1 = set(cls._YEAR_RE.findall(h1.content))
                years2 = set(cls._YEAR_RE.findall(h2.content))
                nums1 = {n for n in cls._NUMBER_RE.findall(h1.content) if n not in years1}
                nums2 = {n for n in cls._NUMBER_RE.findall(h2.content) if n not in years2}
                numeric_conflict = bool(
                    nums1
                    and nums2
                    and nums1.isdisjoint(nums2)
                    and len(shared) >= 4
                    and bool(ctx1["metrics"] & ctx2["metrics"] or (ctx1["channels"] & ctx2["channels"] and ctx1["periods"] & ctx2["periods"]))
                )

                if polarity_conflict or numeric_conflict:
                    conflicts.append(
                        {
                            "source_a": h1.source_id or h1.chunk_id,
                            "source_b": h2.source_id or h2.chunk_id,
                            "shared_terms": sorted(shared)[:6],
                            "conflict_type": "polarity" if polarity_conflict else "numeric",
                            "period": sorted(ctx1["periods"] & ctx2["periods"]) or sorted(ctx1["periods"] | ctx2["periods"]),
                            "scope": {
                                "markets": sorted(ctx1["markets"] | ctx2["markets"]),
                                "channels": sorted(ctx1["channels"] | ctx2["channels"]),
                            },
                            "metric": sorted(ctx1["metrics"] | ctx2["metrics"]),
                            "methodology": sorted(ctx1["methodologies"] | ctx2["methodologies"]),
                            "excerpt_a": h1.content[:140],
                            "excerpt_b": h2.content[:140],
                        }
                    )
        return conflicts

    @classmethod
    def _check_query_entity_relevance(
        cls,
        query: str,
        valid_hits: list[RetrievalHit],
    ) -> tuple[bool, list[str], list[str]]:
        """
        Entity-Absent & Temporal Relevance Gate:
        Rejects queries targeting explicit alphanumeric codes, future product models,
        missing temporal years, or out-of-scope topics absent from all retrieved hits.
        """
        if not valid_hits:
            return True, [], []
        if any(h.source_id == "knowledge_registry" for h in valid_hits):
            return True, [], []

        combined_lower = "\n".join(
            " ".join((h.content or "", str(h.metadata.get("source") or ""), str(h.metadata.get("period") or ""))).lower()
            for h in valid_hits
        )

        # Rule A: Explicit uppercase+digit identifiers (e.g. TET2024FIX, VOUCHER2023LEGACY, Z99FLASH, LLM_SPEC_425)
        for token in cls._ALPHANUM_CODE_RE.findall(query or ""):
            if any(ch.isdigit() for ch in token) and token not in cls._HARMLESS_CODES:
                if not re.search(rf"\b{re.escape(token.lower())}\b", combined_lower):
                    return (
                        False,
                        ["QUERY_ENTITY_ABSENT_IN_EVIDENCE"],
                        [f"Explicit identifier '{token}' in query was not found in any verified published evidence."],
                    )

        # Rule B: Explicit unindexed future model names (e.g. Galaxy S28, iPhone 18)
        for match in cls._FUTURE_MODEL_RE.finditer(query or ""):
            phrase = match.group(0).strip().lower()
            if phrase not in combined_lower:
                return (
                    False,
                    ["QUERY_ENTITY_ABSENT_IN_EVIDENCE"],
                    [f"Target product model '{match.group(0)}' was not found in verified published evidence."],
                )

        # Rule C: Explicit target year (e.g. 2027, 2028) absent from retrieved hits
        requested_quarters = set(cls._QUARTER_RE.findall((query or "").lower()))
        reported_quarters = set(cls._QUARTER_RE.findall(combined_lower))
        if requested_quarters and reported_quarters and requested_quarters.isdisjoint(reported_quarters):
            return (
                False, ["QUERY_TEMPORAL_SCOPE_ABSENT"],
                ["Verified evidence describes a different quarter than the question requests."],
            )
        query_years = set(cls._YEAR_RE.findall(query or ""))
        if query_years:
            hit_years: set[str] = set()
            hit_years.update(cls._YEAR_RE.findall(combined_lower))
            current_year = datetime.now(timezone.utc).year
            if hit_years:
                missing_years = sorted(y for y in query_years if y not in hit_years)
            else:
                missing_years = sorted(y for y in query_years if int(y) > current_year)
            if missing_years:
                return (
                    False,
                    ["QUERY_TEMPORAL_SCOPE_ABSENT"],
                    [f"Target year(s) {', '.join(missing_years)} not present in any retrieved evidence."],
                )

        return True, [], []

    def evaluate(
        self,
        *,
        query: str,
        retrieval_response: RetrievalResponse,
        validation_summary: CitationValidationSummary | None = None,
        min_independent_sources: int = 1,
    ) -> AbstentionDecision:
        q_lower = (query or "").lower()
        reason_codes: list[str] = []
        missing_info: list[str] = []

        # 1. Check metric availability via MarketingDomainIntelligenceLayer
        is_metric_definition_query = bool(self._METRIC_DEFINITION_EXEMPT_RE.search(q_lower)) and not bool(
            self._METRIC_COMPUTE_RE.search(q_lower)
        )
        is_document_policy_query = (
            any(term in q_lower for term in ("guideline", "playbook", "cẩm nang"))
            and not self._METRIC_COMPUTE_RE.search(q_lower)
            and any(
                hit.is_verified_evidence
                and any(term in str(hit.metadata.get("source") or "").lower() for term in ("guideline", "playbook", "cẩm nang"))
                for hit in retrieval_response.results
            )
        )
        unsupported_hits: list[str] = []
        if not (is_metric_definition_query or is_document_policy_query):
            for metric_id, pattern in self._UNSUPPORTED_METRIC_PATTERNS:
                if pattern.search(q_lower):
                    avail = self.knowledge_layer.get_metric_availability(metric_id)
                    if avail == DataAvailabilityStatus.UNSUPPORTED:
                        item = self.knowledge_layer.get_metric(metric_id)
                        reason = item.limitations[0] if item and item.limitations else f"{metric_id} is UNSUPPORTED in current schema."
                        unsupported_hits.append(metric_id)
                        if reason not in missing_info:
                            missing_info.append(reason)

        has_actual_roas_evidence = any(
            ("actual spend" in (h.content or "").lower() or "actual advertising spend" in (h.content or "").lower())
            and "attributed revenue" in (h.content or "").lower()
            for h in retrieval_response.results
        )
        if self._ROAS_UNSUPPORTED_RE.search(q_lower) and not has_actual_roas_evidence:
            roas_item = self.knowledge_layer.get_metric("metric.roas_proxy")
            reason = (
                roas_item.limitations[0]
                if roas_item and roas_item.limitations
                else "Verified ROAS requires audited actual ad spend and multi-touch attribution."
            )
            unsupported_hits.append("metric.roas_proxy")
            if reason not in missing_info:
                missing_info.append(reason)
        elif self._ROAS_PLAIN_RE.search(q_lower) and not self._ROAS_DEFINITION_RE.search(q_lower):
            roas_item = self.knowledge_layer.get_metric("metric.roas_proxy")
            proxy_note = (
                f"ROAS proxy limitation ({roas_item.knowledge_id}): {roas_item.limitations[0]} "
                "Budget is not actual ad spend; revenue is not automatically attributed."
                if roas_item and roas_item.limitations
                else "Verified ROAS requires attributed revenue and actual advertising spend; roas_proxy uses planned budget."
            )
            if self._ROAS_COMPUTE_RE.search(q_lower) and not has_actual_roas_evidence:
                unsupported_hits.append("metric.roas_proxy")
                if proxy_note not in missing_info:
                    missing_info.append(proxy_note)
            elif not retrieval_response.results:
                reason_codes.append("ROAS_PROXY_LIMITATIONS_APPLICABLE")
                if proxy_note not in missing_info:
                    missing_info.append(proxy_note)

        has_supported_aspect = any(tok in q_lower for tok in self._SUPPORTED_OR_PROXY_TERMS) and len(retrieval_response.results) > 0
        if unsupported_hits and not has_supported_aspect:
            return AbstentionDecision(
                status=AbstentionStatus.UNSUPPORTED_BY_DATA,
                can_answer=False,
                reason_codes=["UNSUPPORTED_METRIC_REQUESTED", *unsupported_hits],
                evidence_count=len(retrieval_response.results),
                independent_source_count=0,
                coverage=0.0,
                missing_information=missing_info,
                recommended_next_action="Explain missing schema columns and offer only clearly qualified supported/proxy metrics.",
            )

        # 2. Check explicit external data requirements
        external_topics = [term for term in self._EXTERNAL_DATA_TERMS if term in q_lower]
        if external_topics and not is_metric_definition_query and not any(
            hit.is_verified_evidence and hit.source_id != "knowledge_registry"
            and hit.metadata.get("source_tier") in {"GOVERNMENT_INDUSTRY_RESEARCH", "PROFESSIONAL_PUBLICATION", "COMPANY_REPORT_CASE_STUDY"}
            and all(topic in hit.content.lower() for topic in external_topics)
            for hit in retrieval_response.results
        ):
            return AbstentionDecision(
                status=AbstentionStatus.REQUIRES_EXTERNAL_DATA,
                can_answer=False,
                reason_codes=["REQUIRES_EXTERNAL_DATA"],
                evidence_count=0,
                independent_source_count=0,
                coverage=0.0,
                missing_information=["External market, competitor, or verified industry benchmark data is required."],
                recommended_next_action="Supply verified external research or benchmark datasets before drawing conclusions.",
            )

        # 3. Benchmark incomplete metadata warning check
        if KnowledgeType.BENCHMARK.value in retrieval_response.retrieval_trace.selected_knowledge_types and not retrieval_response.results:
            return AbstentionDecision(
                status=AbstentionStatus.INVALID_EVIDENCE,
                can_answer=False,
                reason_codes=["INCOMPLETE_OR_MISSING_BENCHMARK_METADATA"],
                evidence_count=0,
                independent_source_count=0,
                coverage=0.0,
                missing_information=["Benchmark requires verified source, market, industry, channel, period, metric_definition, and comparability_limitations."],
                recommended_next_action="Reject unsourced or incomplete benchmarks and request sourced reference data.",
            )

        # 4. Citation validation & provenance completeness check
        if validation_summary is not None:
            valid_citations = validation_summary.valid_citations
            invalid_citations = validation_summary.invalid_citations
            indep_sources = validation_summary.independent_source_count
            valid_hits = [h for h in retrieval_response.results if any(c.chunk_id == h.chunk_id for c in valid_citations)]
            if invalid_citations and not valid_citations:
                return AbstentionDecision(
                    status=AbstentionStatus.INVALID_EVIDENCE,
                    can_answer=False,
                    reason_codes=["ALL_CITATIONS_INVALID", *{rc for ic in invalid_citations for rc in ic.reason_codes}],
                    evidence_count=0,
                    independent_source_count=0,
                    coverage=0.0,
                    missing_information=["Retrieved evidence failed verification, hash, or provenance checks."],
                    recommended_next_action="Re-index or verify canonical sources before answering.",
                )
        else:
            valid_hits = [h for h in retrieval_response.results if h.is_verified_evidence and self._has_complete_provenance(h)]
            indep_sources = len({str(h.source_id or h.knowledge_id or h.chunk_id) for h in valid_hits})
            if retrieval_response.results and not valid_hits:
                return AbstentionDecision(
                    status=AbstentionStatus.INVALID_EVIDENCE,
                    can_answer=False,
                    reason_codes=["INCOMPLETE_PROVENANCE_OR_UNVERIFIED"],
                    evidence_count=0,
                    independent_source_count=0,
                    coverage=0.0,
                    missing_information=["Retrieved items lack required provenance or verification status."],
                    recommended_next_action="Verify knowledge items and complete provenance metadata.",
                )

        if not valid_hits:
            return AbstentionDecision(
                status=AbstentionStatus.INSUFFICIENT_EVIDENCE,
                can_answer=False,
                reason_codes=["NO_VERIFIED_EVIDENCE_FOUND", *reason_codes],
                evidence_count=0,
                independent_source_count=0,
                coverage=0.0,
                missing_information=missing_info or ["No verified knowledge chunks matched the query."],
                recommended_next_action="Broaden search terms or ingest/publish verified source documents.",
            )

        # 5. Contradictory evidence check across independent sources
        conflicts = self._detect_conflicts(valid_hits)
        if conflicts:
            return AbstentionDecision(
                status=AbstentionStatus.CONFLICTING_EVIDENCE,
                can_answer=False,
                reason_codes=["CONFLICTING_SOURCES_DETECTED"],
                evidence_count=len(valid_hits),
                independent_source_count=indep_sources,
                coverage=0.5,
                missing_information=["Independent verified sources report conflicting claims."],
                conflicting_evidence=conflicts,
                recommended_next_action="Present both conflicting sources explicitly and request source reconciliation.",
            )

        # 5b. Entity-Absent & Temporal Relevance Gate
        entity_ok, gate_codes, gate_missing = self._check_query_entity_relevance(query, valid_hits)
        if not entity_ok:
            return AbstentionDecision(
                status=AbstentionStatus.INSUFFICIENT_EVIDENCE,
                can_answer=False,
                reason_codes=gate_codes,
                evidence_count=len(valid_hits),
                independent_source_count=indep_sources,
                coverage=0.0,
                missing_information=gate_missing,
                recommended_next_action="Abstain because target entity, identifier, or temporal period is absent from verified evidence.",
            )

        # 6. Claim coverage & partial-answer check
        coverage = 1.0
        if validation_summary is not None and validation_summary.claims:
            supported_count = sum(1 for c in validation_summary.claims if c.supported)
            coverage = round(supported_count / len(validation_summary.claims), 4)
            if supported_count == 0:
                return AbstentionDecision(
                    status=AbstentionStatus.INSUFFICIENT_EVIDENCE,
                    can_answer=False,
                    reason_codes=["ZERO_CLAIM_EVIDENCE_COVERAGE"],
                    evidence_count=len(valid_hits),
                    independent_source_count=indep_sources,
                    coverage=0.0,
                    missing_information=validation_summary.unsupported_claims,
                    recommended_next_action="Do not assert unsupported claims; retrieve targeted evidence.",
                )
            if supported_count < len(validation_summary.claims):
                reason_codes.append("PARTIAL_CLAIM_COVERAGE")
                missing_info.extend(validation_summary.unsupported_claims)

        if unsupported_hits and has_supported_aspect:
            reason_codes.append("PARTIAL_METRIC_SUPPORT")
            coverage = min(coverage, 0.5)

        if indep_sources < min_independent_sources:
            reason_codes.append("LOW_SOURCE_DIVERSITY")
            coverage = min(coverage, 0.5)
            missing_info.append(f"Only {indep_sources} independent source(s) available (minimum {min_independent_sources}).")

        if retrieval_response.degraded:
            reason_codes.append("DEGRADED_RETRIEVAL_BACKEND")

        if reason_codes and any(
            rc in reason_codes for rc in ("PARTIAL_CLAIM_COVERAGE", "PARTIAL_METRIC_SUPPORT", "LOW_SOURCE_DIVERSITY")
        ):
            return AbstentionDecision(
                status=AbstentionStatus.PARTIAL_EVIDENCE,
                can_answer=True,
                reason_codes=reason_codes,
                evidence_count=len(valid_hits),
                independent_source_count=indep_sources,
                coverage=coverage,
                missing_information=missing_info,
                recommended_next_action="Answer only the supported sub-questions and explicitly state missing/unsupported parts.",
            )

        return AbstentionDecision(
            status=AbstentionStatus.SUFFICIENT_EVIDENCE,
            can_answer=True,
            reason_codes=reason_codes or ["EVIDENCE_VERIFIED_AND_SUFFICIENT"],
            evidence_count=len(valid_hits),
            independent_source_count=indep_sources,
            coverage=coverage,
            missing_information=[],
            recommended_next_action="Proceed with citation-grounded response.",
        )
