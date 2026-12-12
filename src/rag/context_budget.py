from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, Field

from src.core.knowledge.taxonomy import KnowledgeType
from src.rag.citations import CitationRecord
from src.rag.sanitization import sanitize_untrusted_text, wrap_untrusted_context
from src.rag.schemas import RetrievalHit

AGENT_KNOWLEDGE_SCOPES: dict[str, dict[str, Any]] = {
    "MarketingRouterAgent": {
        "knowledge_types": [
            KnowledgeType.CONCEPT,
            KnowledgeType.CASE_STUDY,
            KnowledgeType.BEST_PRACTICE,
            KnowledgeType.PRINCIPLE,
        ],
        "max_tokens": 800,
    },
    "Data Analyst Agent": {
        "knowledge_types": [
            KnowledgeType.FORMULA,
            KnowledgeType.METRIC,
            KnowledgeType.DECISION_RULE,
            KnowledgeType.CONCEPT,
            KnowledgeType.TERMINOLOGY,
        ],
        "max_tokens": 1200,
    },
    "Market Research Agent": {
        "knowledge_types": [
            KnowledgeType.BENCHMARK,
            KnowledgeType.PRINCIPLE,
            KnowledgeType.CASE_STUDY,
            KnowledgeType.METHODOLOGY,
        ],
        "max_tokens": 1200,
    },
    "Campaign Performance Agent": {
        "knowledge_types": [
            KnowledgeType.DECISION_RULE,
            KnowledgeType.BENCHMARK,
            KnowledgeType.METRIC,
            KnowledgeType.FORMULA,
            KnowledgeType.CASE_STUDY,
        ],
        "max_tokens": 1200,
    },
    "Product Strategy Agent": {
        "knowledge_types": [
            KnowledgeType.FRAMEWORK,
            KnowledgeType.CASE_STUDY,
            KnowledgeType.CONCEPT,
            KnowledgeType.BEST_PRACTICE,
        ],
        "max_tokens": 1200,
    },
    "Creative Researcher Agent": {
        "knowledge_types": [
            KnowledgeType.BEST_PRACTICE,
            KnowledgeType.FRAMEWORK,
            KnowledgeType.CASE_STUDY,
            KnowledgeType.TERMINOLOGY,
        ],
        "max_tokens": 1200,
    },
    "Insight Synthesizer Agent": {
        "knowledge_types": [
            KnowledgeType.FRAMEWORK,
            KnowledgeType.DECISION_RULE,
            KnowledgeType.CASE_STUDY,
            KnowledgeType.BENCHMARK,
        ],
        "max_tokens": 2200,
    },
}

_TIER1_TYPES = frozenset(
    {
        KnowledgeType.FORMULA.value,
        KnowledgeType.METRIC.value,
        KnowledgeType.DECISION_RULE.value,
        KnowledgeType.BENCHMARK.value,
    }
)


def estimate_tokens(text: str) -> int:
    """Zero-dependency bilingual (VI/EN) token count estimator."""
    cleaned = (text or "").strip()
    if not cleaned:
        return 0
    return max(1, math.ceil(len(cleaned) / 3.8))


class BudgetedContext(BaseModel):
    formatted_context: str = ""
    included_citations: list[dict[str, Any]] = Field(default_factory=list)
    dropped_count: int = 0
    estimated_tokens: int = 0
    budget_tokens: int = 1200


class ContextBudgetManager:
    """
    Prioritizes, deduplicates, and packs verified retrieval hits + citations into a bounded token budget.
    Preserves [CIT:<citation_id> | source:<source_id> | status:<verification_status>] tags cleanly.
    """

    def __init__(self, *, max_chunks_per_source: int = 2) -> None:
        self.max_chunks_per_source = max(1, int(max_chunks_per_source))

    @staticmethod
    def _priority_key(hit: RetrievalHit) -> tuple[int, int]:
        if hit.source_id == "knowledge_registry" or hit.knowledge_type in _TIER1_TYPES:
            tier = 0
        elif hit.is_verified_evidence:
            tier = 1
        else:
            tier = 2
        rank = hit.final_rank if hit.final_rank is not None else 999
        return (tier, rank)

    def pack(
        self,
        hits: list[RetrievalHit],
        citations: list[CitationRecord],
        *,
        max_tokens: int = 1200,
    ) -> BudgetedContext:
        if not hits:
            return BudgetedContext(budget_tokens=max_tokens)

        cit_by_chunk = {c.chunk_id: c for c in citations}
        ordered_hits = sorted(hits, key=self._priority_key)

        seen_keys: set[tuple[str, str, str]] = set()
        per_source_counts: dict[str, int] = {}
        blocks: list[str] = []
        included_cits: list[dict[str, Any]] = []
        dropped = 0
        used_tokens = 0

        for hit in ordered_hits:
            cit = cit_by_chunk.get(hit.chunk_id)
            cit_id = cit.citation_id if cit is not None else f"cit_{hit.chunk_id[:12]}"
            content_hash = cit.content_hash if cit is not None else str((hit.metadata or {}).get("content_hash") or "")
            source_id = hit.source_id or "unknown"
            dedup_key = (source_id, hit.chunk_id, content_hash)
            if dedup_key in seen_keys:
                continue

            if source_id != "knowledge_registry":
                src_cnt = per_source_counts.get(source_id, 0)
                if src_cnt >= self.max_chunks_per_source:
                    dropped += 1
                    continue

            ver_status = (
                cit.verification_status
                if cit is not None
                else (hit.verification_status or "unknown")
            )
            clean_content, _ = sanitize_untrusted_text(hit.content.strip())
            block = f"[CIT:{cit_id} | source:{source_id} | status:{ver_status}] {clean_content}"
            block_tokens = estimate_tokens(block)

            if blocks and (used_tokens + block_tokens > max_tokens):
                dropped += 1
                continue

            seen_keys.add(dedup_key)
            if source_id != "knowledge_registry":
                per_source_counts[source_id] = per_source_counts.get(source_id, 0) + 1
            blocks.append(block)
            used_tokens += block_tokens

            if cit is not None:
                included_cits.append(
                    {
                        "citation_id": cit.citation_id,
                        "source_id": cit.source_id,
                        "chunk_id": cit.chunk_id,
                        "source_title": cit.source_title,
                        "source_type": cit.source_type,
                        "verification_status": cit.verification_status,
                        "retrieval_method": cit.retrieval_method,
                        "retrieval_rank": cit.retrieval_rank,
                        "evidence_origin": cit.evidence_origin,
                        "is_verified": cit.is_verified,
                    }
                )
            else:
                included_cits.append(
                    {
                        "citation_id": cit_id,
                        "source_id": source_id,
                        "chunk_id": hit.chunk_id,
                        "source_title": str((hit.metadata or {}).get("source") or source_id),
                        "source_type": hit.knowledge_type or "CONCEPT",
                        "verification_status": ver_status,
                        "retrieval_method": hit.retrieval_method,
                        "retrieval_rank": hit.final_rank,
                        "evidence_origin": "background_knowledge",
                        "is_verified": bool(hit.is_verified_evidence),
                    }
                )

        return BudgetedContext(
            formatted_context=wrap_untrusted_context("\n\n".join(blocks), source_label="rag_v2_evidence"),
            included_citations=included_cits,
            dropped_count=dropped,
            estimated_tokens=used_tokens,
            budget_tokens=max_tokens,
        )
