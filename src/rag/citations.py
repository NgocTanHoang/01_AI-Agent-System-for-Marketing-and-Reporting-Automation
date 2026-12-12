from __future__ import annotations

import hashlib
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    ReliabilityLevel,
    VerificationStatus,
)
from src.rag.bm25 import DualTokenizer
from src.rag.schemas import RetrievalHit, utc_now_iso

EvidenceOrigin = Literal["direct_source", "secondary_source", "background_knowledge", "internal_data"]
ClaimOriginType = Literal["direct_source", "secondary_source", "background_knowledge", "internal_data", "inference"]

_DISALLOWED_VERIFICATION = {
    VerificationStatus.UNVERIFIED.value,
    VerificationStatus.DEPRECATED.value,
    "rejected",
    "archived",
    "quarantined",
    "draft",
    "pending_review",
    "deleted",
    "failed",
}


def compute_chunk_content_hash(text: str) -> str:
    """Compute full SHA-256 hex digest of UTF-8 chunk content."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _infer_evidence_origin(meta: dict[str, Any]) -> EvidenceOrigin:
    source_tier = str(meta.get("source_tier") or "")
    origin_cat = str(meta.get("origin_category") or "")
    if source_tier == KnowledgeSourceTier.INTERNAL_PROJECT_DATA.value or origin_cat == KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET.value:
        return "internal_data"
    if source_tier in {
        KnowledgeSourceTier.GOVERNMENT_INDUSTRY_RESEARCH.value,
        KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
    }:
        return "direct_source"
    if source_tier == KnowledgeSourceTier.PROFESSIONAL_PUBLICATION.value:
        return "secondary_source"
    return "background_knowledge"


class CitationRecord(BaseModel):
    citation_id: str
    source_id: str
    chunk_id: str
    content_hash: str
    source_title: str
    source_type: str
    source_uri: str | None = None
    page_number: int | None = None
    section_heading: str | None = None
    source_version: str = "1.0.0"
    verification_status: str
    retrieval_method: str
    retrieval_rank: int | None = None
    retrieval_score: float | None = None
    created_at: str = Field(default_factory=utc_now_iso)
    evidence_origin: EvidenceOrigin = "background_knowledge"
    is_verified: bool = True


class InvalidCitationRecord(BaseModel):
    citation_id: str
    source_id: str
    chunk_id: str
    reason_codes: list[str] = Field(default_factory=list)
    detail: str


TemporalGroundingStatus = Literal["not_applicable", "supported", "missing_temporal_evidence", "temporal_contradiction"]


class ClaimRecord(BaseModel):
    claim_id: str
    text: str
    citation_ids: list[str] = Field(default_factory=list)
    supported: bool = False
    origin_type: ClaimOriginType = "inference"
    unsupported_reason: str | None = None
    grounding_status: Literal["supported", "unverified", "contradicted"] = "unverified"
    grounding_confidence: float = 0.0
    temporal_grounding_status: TemporalGroundingStatus = "not_applicable"


class CitationValidationSummary(BaseModel):
    valid_citations: list[CitationRecord] = Field(default_factory=list)
    invalid_citations: list[InvalidCitationRecord] = Field(default_factory=list)
    claims: list[ClaimRecord] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    independent_source_count: int = 0


class GroundedAnswer(BaseModel):
    answer: str
    claims: list[ClaimRecord] = Field(default_factory=list)
    citations: list[CitationRecord] = Field(default_factory=list)
    invalid_citations: list[InvalidCitationRecord] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    abstention: Any = None


class CitationBuilder:
    """Constructs CitationRecord objects strictly from actual retrieved hits without inventing metadata."""

    @staticmethod
    def from_retrieval_hits(hits: list[RetrievalHit]) -> list[CitationRecord]:
        citations: list[CitationRecord] = []
        for idx, hit in enumerate(hits, start=1):
            meta = hit.metadata or {}
            chunk_hash = compute_chunk_content_hash(hit.content)
            raw_uri = str(meta.get("source_url") or meta.get("source_uri") or "").strip() or None
            raw_page = meta.get("page_number")
            page_num = int(raw_page) if isinstance(raw_page, int) and not isinstance(raw_page, bool) and raw_page > 0 else None
            section = str(meta.get("section_path") or meta.get("section_heading") or "").strip() or None
            source_title = str(meta.get("source") or meta.get("source_title") or hit.knowledge_id or hit.source_id or "unknown").strip()
            source_type = str(hit.knowledge_type or meta.get("knowledge_type") or meta.get("file_format") or "knowledge_chunk")
            source_version = str(meta.get("version") or meta.get("source_version") or "1.0.0")
            ver_status = str(hit.verification_status or meta.get("verification_status") or VerificationStatus.UNVERIFIED.value)
            score = hit.rrf_score if hit.rrf_score is not None else (hit.bm25_score if hit.bm25_score is not None else hit.dense_similarity)
            source_id = str(hit.source_id or meta.get("source_id") or "unknown")
            identity = "\x1f".join((source_id, hit.chunk_id, source_version, chunk_hash))

            citations.append(
                CitationRecord(
                    citation_id=f"cit_{compute_chunk_content_hash(identity)[:20]}",
                    source_id=source_id,
                    chunk_id=hit.chunk_id,
                    content_hash=chunk_hash,
                    source_title=source_title,
                    source_type=source_type,
                    source_uri=raw_uri,
                    page_number=page_num,
                    section_heading=section,
                    source_version=source_version,
                    verification_status=ver_status,
                    retrieval_method=hit.retrieval_method,
                    retrieval_rank=hit.final_rank or hit.dense_rank or hit.bm25_rank or idx,
                    retrieval_score=score,
                    evidence_origin=_infer_evidence_origin(meta),
                    is_verified=hit.is_verified_evidence,
                )
            )
        return citations

    @staticmethod
    def select_relevant_hits(query: str, hits: list[RetrievalHit]) -> list[RetrievalHit]:
        """Keep lexical support for the query separate from retrieval rank and provenance."""
        terms = set(CitationValidator._normalize_content_tokens(query))
        if not terms or not hits:
            return hits
        scored = []
        for hit in hits:
            meta = hit.metadata or {}
            title = " ".join(str(value) for value in (
                hit.knowledge_id or "", meta.get("source_title") or "", meta.get("source") or "",
            ))
            terms_in_title = terms & set(CitationValidator._normalize_content_tokens(title))
            terms_in_text = terms & set(CitationValidator._normalize_content_tokens(hit.content))
            scored.append((hit, len(terms_in_text) + len(terms_in_title), len(terms_in_text | terms_in_title)))
        best = max(score for _, score, _ in scored)
        if best < 3:
            return hits
        threshold = max(2, 0.55 * best)
        return [hit for hit, score, overlap in scored if score >= threshold and overlap >= 1]


class CitationValidator:
    """
    Validates citations and claims across four distinct layers:
    1. Structural citation validation
    2. Evidence integrity validation against canonical store
    3. Deterministic contradiction checks (negation, polarity, numeric, time-period, entity)
    4. Deterministic grounding confidence (never treats raw token overlap alone as sufficient)
    """

    _SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
    _NEGATION_TOKENS = {
        "not", "no", "never", "none", "cannot", "cant", "can't", "wont", "won't",
        "dont", "don't", "doesnt", "doesn't", "didnt", "didn't", "isnt", "isn't",
        "arent", "aren't", "wasnt", "wasn't", "werent", "weren't", "without",
        "lack", "lacks", "lacking", "neither", "nor",
        "không", "chưa", "chẳng", "thiếu",
    }
    _NEGATION_PHRASES = ("không hề", "không có", "failed to")
    _POSITIVE_POLARITY = {"increase", "increased", "higher", "grow", "growth", "scale", "recommend", "tăng", "nên"}
    _NEGATIVE_POLARITY = {"decrease", "decreased", "lower", "decline", "drop", "avoid", "stop", "giảm", "không nên"}
    _STOPWORDS = {
        "the", "and", "for", "with", "that", "this", "from", "into", "are", "was", "were",
        "has", "have", "had", "does", "did", "can", "will", "about", "their", "our", "your",
        "của", "cho", "với", "các", "những", "này", "được", "trong", "trên", "tại",
    }
    _QUARTER_RE = re.compile(r"\b(q[1-4])\s*[-_/]?\s*(20\d{2})\b", re.IGNORECASE)
    _YEAR_MONTH_RE = re.compile(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])\b")
    _YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
    _RELATIVE_TIME_RE = re.compile(
        r"\b(?:last|this|next|previous|current)\s+(?:year|quarter|month|week)\b|"
        r"\b(?:yesterday|today|tomorrow)\b|"
        r"quý trước|quý này|tháng trước|tháng này|năm ngoái|năm nay|tuần trước|hôm qua|hôm nay",
        re.IGNORECASE,
    )
    _QUANT_NUMBER_RE = re.compile(r"(?<![A-Za-z])\d+(?:[.,]\d+)?%?(?![A-Za-z])")
    _MODEL_ENTITY_RE = re.compile(r"\b(?:galaxy\s+s\d+|iphone\s+\d+|pixel\s+\d+|tiktok|facebook|meta|youtube|instagram|google|shopee|lazada|hanoi|hcmc|vietnam|di\s+dong\s+viet)\b", re.IGNORECASE)
    _PROPER_NOUN_RE = re.compile(r"\b[A-Z][A-Za-z0-9]{2,}\b")

    @classmethod
    def _normalize_content_tokens(cls, text: str) -> list[str]:
        raw = DualTokenizer.tokenize_normalized(text)
        out: list[str] = []
        for tok in raw:
            if len(tok) < 3 or tok in cls._STOPWORDS or tok in cls._NEGATION_TOKENS:
                continue
            # Light deterministic English suffix folding for legitimate paraphrases
            if tok.endswith("ies") and len(tok) > 4:
                tok = tok[:-3] + "y"
            elif tok.endswith("es") and len(tok) > 4:
                tok = tok[:-2]
            elif tok.endswith("ed") and len(tok) > 4:
                tok = tok[:-2]
            elif tok.endswith("s") and not tok.endswith("ss") and len(tok) > 4:
                tok = tok[:-1]
            out.append(tok)
        return out

    @classmethod
    def _has_negation(cls, text: str) -> bool:
        lower = (text or "").lower()
        if any(phrase in lower for phrase in cls._NEGATION_PHRASES):
            return True
        tokens = set(re.findall(r"[a-zA-ZÀ-ỹ0-9']+", lower))
        return bool(tokens & cls._NEGATION_TOKENS)

    @classmethod
    def _extract_periods(cls, text: str) -> set[str]:
        lower = (text or "").lower()
        periods: set[str] = set()
        for q, yr in cls._QUARTER_RE.findall(lower):
            periods.add(f"{q.lower()}_{yr}")
        for yr, mo in cls._YEAR_MONTH_RE.findall(lower):
            periods.add(f"{yr}-{int(mo):02d}")
        if not periods:
            for yr in cls._YEAR_RE.findall(lower):
                periods.add(yr)
        return periods

    @classmethod
    def _extract_quant_numbers(cls, text: str) -> set[str]:
        years = set(cls._YEAR_RE.findall(text or ""))
        return {m for m in cls._QUANT_NUMBER_RE.findall(text or "") if m not in years}

    @classmethod
    def _extract_entities(cls, text: str) -> set[str]:
        entities = {m.lower() for m in cls._MODEL_ENTITY_RE.findall(text or "")}
        for idx, match in enumerate(cls._PROPER_NOUN_RE.finditer(text or "")):
            word = match.group(0)
            # Ignore sentence-initial common determiners/pronouns unless multi-cap or known entity
            if idx == 0 and word.lower() in {"the", "this", "that", "in", "on", "for", "an", "a", "claim", "unknown"}:
                continue
            if word.lower() not in cls._NEGATION_TOKENS:
                entities.add(word.lower())
        return entities

    @classmethod
    def _evaluate_temporal_grounding(cls, claim_text: str, evidence_text: str) -> tuple[TemporalGroundingStatus, str | None]:
        c_periods = cls._extract_periods(claim_text)
        e_periods = cls._extract_periods(evidence_text)
        c_rel = {m.lower() for m in cls._RELATIVE_TIME_RE.findall(claim_text or "")}
        e_rel = {m.lower() for m in cls._RELATIVE_TIME_RE.findall(evidence_text or "")}

        if not c_periods and not c_rel:
            return "not_applicable", None

        if c_periods:
            if not e_periods:
                return "missing_temporal_evidence", "TEMPORAL_EVIDENCE_MISSING"
            if not c_periods.issubset(e_periods):
                return "temporal_contradiction", "TIME_PERIOD_MISMATCH"

        if c_rel:
            if not e_rel or not c_rel.issubset(e_rel):
                return "missing_temporal_evidence", "TEMPORAL_EVIDENCE_MISSING"

        return "supported", None

    @classmethod
    def _check_deterministic_contradictions(cls, claim_text: str, evidence_text: str) -> str | None:
        if cls._has_negation(claim_text) != cls._has_negation(evidence_text):
            return "NEGATION_CONTRADICTION"

        c_raw = set(DualTokenizer.tokenize_normalized(claim_text))
        e_raw = set(DualTokenizer.tokenize_normalized(evidence_text))
        c_pos, c_neg = bool(c_raw & cls._POSITIVE_POLARITY), bool(c_raw & cls._NEGATIVE_POLARITY)
        e_pos, e_neg = bool(e_raw & cls._POSITIVE_POLARITY), bool(e_raw & cls._NEGATIVE_POLARITY)
        if (c_pos and e_neg and not c_neg) or (c_neg and e_pos and not c_pos):
            return "POLARITY_CONTRADICTION"

        c_nums = cls._extract_quant_numbers(claim_text)
        e_nums = cls._extract_quant_numbers(evidence_text)
        if c_nums and (not e_nums or not c_nums.issubset(e_nums)):
            return "NUMERIC_MISMATCH"

        temporal_status, temporal_reason = cls._evaluate_temporal_grounding(claim_text, evidence_text)
        if temporal_status == "temporal_contradiction":
            return temporal_reason

        c_entities = cls._extract_entities(claim_text)
        e_lower = (evidence_text or "").lower()
        e_entities = cls._extract_entities(evidence_text)
        missing_entities = [ent for ent in c_entities if ent not in e_entities and ent not in e_lower]
        if missing_entities:
            return "ENTITY_MISMATCH"

        return None

    @classmethod
    def evaluate_claim_grounding_detailed(
        cls,
        claim_text: str,
        evidence_text: str,
    ) -> tuple[bool, Literal["supported", "unverified", "contradicted"], float, str | None, TemporalGroundingStatus]:
        """Deterministically evaluate claim grounding including explicit temporal grounding status."""
        temporal_status, temporal_reason = cls._evaluate_temporal_grounding(claim_text, evidence_text)
        contradiction = cls._check_deterministic_contradictions(claim_text, evidence_text)
        if contradiction is not None:
            return False, "contradicted", 0.0, contradiction, temporal_status

        if temporal_status == "missing_temporal_evidence":
            return False, "unverified", 0.0, temporal_reason, temporal_status

        claim_tokens = cls._normalize_content_tokens(claim_text)
        if not claim_tokens:
            return False, "unverified", 0.0, "INSUFFICIENT_GROUNDING_EVIDENCE", temporal_status

        ev_tokens = set(cls._normalize_content_tokens(evidence_text))
        unique_claim = set(claim_tokens)
        overlap = sum(1 for tok in unique_claim if tok in ev_tokens)
        ratio = round(overlap / max(len(unique_claim), 1), 4)

        if len(unique_claim) <= 2:
            is_supported = ratio >= 0.8
        else:
            is_supported = overlap >= 2 and ratio >= 0.5

        if not is_supported:
            return False, "unverified", ratio, "INSUFFICIENT_GROUNDING_EVIDENCE", temporal_status
        return True, "supported", ratio, None, temporal_status

    @classmethod
    def evaluate_claim_grounding(cls, claim_text: str, evidence_text: str) -> tuple[bool, Literal["supported", "unverified", "contradicted"], float, str | None]:
        """Deterministically evaluate claim grounding against evidence text."""
        ok, g_status, ratio, reason, _ = cls.evaluate_claim_grounding_detailed(claim_text, evidence_text)
        return ok, g_status, ratio, reason

    @classmethod
    def _claim_supported_by_text(cls, claim_text: str, evidence_text: str) -> bool:
        supported, _, _, _ = cls.evaluate_claim_grounding(claim_text, evidence_text)
        return supported

    @classmethod
    def _validate_structure(cls, cit: CitationRecord) -> list[str]:
        reasons: list[str] = []
        src_id = str(cit.source_id or "").strip()
        if not src_id or src_id.lower() == "unknown":
            reasons.append("INVALID_SOURCE_ID")
        if not str(cit.chunk_id or "").strip():
            reasons.append("MISSING_CHUNK_ID")
        if not str(cit.retrieval_method or "").strip():
            reasons.append("MISSING_RETRIEVAL_METHOD")
        if not str(cit.source_version or "").strip():
            reasons.append("INVALID_VERSION")
        if not cls._SHA256_RE.match(str(cit.content_hash or "")):
            reasons.append("INVALID_CONTENT_HASH")
        return reasons

    @staticmethod
    def _validate_evidence_integrity(cit: CitationRecord, stored: dict[str, Any] | None) -> list[str]:
        if stored is None:
            return ["CHUNK_NOT_FOUND"]
        reasons: list[str] = []
        stored_source_id = str(stored.get("source_id") or "")
        stored_text = str(stored.get("text") or stored.get("content") or "")
        stored_hash = str(stored.get("chunk_content_hash") or compute_chunk_content_hash(stored_text))
        stored_version = str(stored.get("version") or stored.get("source_version") or "")
        stored_meta = dict(stored.get("metadata") or {})
        stored_ver_status = str(
            stored.get("verification_status")
            or stored_meta.get("verification_status")
            or ""
        ).lower()
        lifecycle_status = str(stored.get("lifecycle_status") or "").upper()
        is_deleted = bool(stored.get("is_deleted", False))
        source_tier = str(stored.get("source_tier") or stored_meta.get("source_tier") or "")
        origin_cat = str(stored.get("origin_category") or stored_meta.get("origin_category") or "")
        rel_level = str(stored.get("reliability_level") or stored_meta.get("reliability_level") or "")

        if stored_source_id and stored_source_id != cit.source_id:
            reasons.append("SOURCE_MISMATCH")
        if is_deleted or lifecycle_status in {"DEPRECATED", "ARCHIVED", "REJECTED", "QUARANTINED", "DRAFT", "PENDING_REVIEW"}:
            reasons.append("SOURCE_NOT_ACTIVE")
        if stored_hash != cit.content_hash:
            reasons.append("CONTENT_HASH_MISMATCH")
        if stored_version and stored_version != cit.source_version:
            reasons.append("VERSION_MISMATCH")
        if stored_ver_status in _DISALLOWED_VERIFICATION or cit.verification_status.lower() in _DISALLOWED_VERIFICATION:
            reasons.append("UNVERIFIED_SOURCE")
        if (
            source_tier == KnowledgeSourceTier.LLM_GENERATED.value
            or origin_cat == KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value
            or rel_level == ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value
        ):
            reasons.append("LLM_GENERATED_QUARANTINED")
        return reasons

    def validate(
        self,
        *,
        citations: list[CitationRecord],
        chunk_store: dict[str, dict[str, Any]],
        claims: list[ClaimRecord] | None = None,
    ) -> CitationValidationSummary:
        valid: list[CitationRecord] = []
        invalid: list[InvalidCitationRecord] = []
        valid_by_id: dict[str, tuple[CitationRecord, str]] = {}

        for cit in citations:
            reasons = self._validate_structure(cit)
            stored = chunk_store.get(cit.chunk_id)
            reasons.extend(self._validate_evidence_integrity(cit, stored))
            # Deduplicate while preserving order
            reasons = list(dict.fromkeys(reasons))

            if reasons:
                invalid.append(
                    InvalidCitationRecord(
                        citation_id=cit.citation_id,
                        source_id=cit.source_id,
                        chunk_id=cit.chunk_id,
                        reason_codes=reasons,
                        detail=f"Citation rejected: {', '.join(reasons)}",
                    )
                )
            else:
                valid.append(cit)
                stored_text = str(stored.get("text") or stored.get("content") or "") if stored else ""
                valid_by_id[cit.citation_id] = (cit, stored_text)

        validated_claims: list[ClaimRecord] = []
        unsupported_claims: list[str] = []
        for claim in claims or []:
            matched_ids: list[str] = []
            best_conf = 0.0
            contradiction_reasons: list[str] = []
            temporal_statuses: list[TemporalGroundingStatus] = []
            for cid in claim.citation_ids:
                if cid not in valid_by_id:
                    continue
                _, ev_text = valid_by_id[cid]
                ok, g_status, conf, g_reason, t_status = self.evaluate_claim_grounding_detailed(claim.text, ev_text)
                temporal_statuses.append(t_status)
                if ok:
                    matched_ids.append(cid)
                    best_conf = max(best_conf, conf)
                elif g_status == "contradicted" and g_reason:
                    contradiction_reasons.append(g_reason)

            if matched_ids:
                first_cit = valid_by_id[matched_ids[0]][0]
                matched_temporal: TemporalGroundingStatus = (
                    "supported" if "supported" in temporal_statuses else (temporal_statuses[0] if temporal_statuses else "not_applicable")
                )
                validated_claims.append(
                    claim.model_copy(
                        update={
                            "citation_ids": matched_ids,
                            "supported": True,
                            "origin_type": first_cit.evidence_origin,
                            "unsupported_reason": None,
                            "grounding_status": "supported",
                            "grounding_confidence": best_conf,
                            "temporal_grounding_status": matched_temporal,
                        }
                    )
                )
            else:
                final_status: Literal["unverified", "contradicted"] = "contradicted" if contradiction_reasons else "unverified"
                if "temporal_contradiction" in temporal_statuses:
                    final_temporal: TemporalGroundingStatus = "temporal_contradiction"
                elif "missing_temporal_evidence" in temporal_statuses:
                    final_temporal = "missing_temporal_evidence"
                elif temporal_statuses:
                    final_temporal = temporal_statuses[0]
                elif self._extract_periods(claim.text) or self._RELATIVE_TIME_RE.search(claim.text or ""):
                    fallback_t = [
                        self._evaluate_temporal_grounding(claim.text, ev_t)[0]
                        for _, ev_t in valid_by_id.values()
                    ]
                    if "temporal_contradiction" in fallback_t:
                        final_temporal = "temporal_contradiction"
                    else:
                        final_temporal = "missing_temporal_evidence"
                else:
                    final_temporal = "not_applicable"

                reason = (
                    f"Contradiction detected ({', '.join(dict.fromkeys(contradiction_reasons))})."
                    if contradiction_reasons
                    else (
                        "Temporal claim not supported by evidence (TEMPORAL_EVIDENCE_MISSING)."
                        if final_temporal == "missing_temporal_evidence"
                        else (
                            "No valid supporting citation matched the claim content."
                            if claim.citation_ids
                            else "Claim has no attached citations."
                        )
                    )
                )
                unsupported_claims.append(claim.text)
                validated_claims.append(
                    claim.model_copy(
                        update={
                            "citation_ids": [],
                            "supported": False,
                            "origin_type": "inference",
                            "unsupported_reason": reason,
                            "grounding_status": final_status,
                            "grounding_confidence": 0.0,
                            "temporal_grounding_status": final_temporal,
                        }
                    )
                )

        independent_sources = len({c.source_id for c in valid})
        return CitationValidationSummary(
            valid_citations=valid,
            invalid_citations=invalid,
            claims=validated_claims,
            unsupported_claims=unsupported_claims,
            independent_source_count=independent_sources,
        )
