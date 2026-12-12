from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Any

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    ReliabilityLevel,
    VerificationStatus,
)
from src.core.utils.state_manager import redact_sensitive_text
from src.rag.bm25 import BM25OkapiIndex
from src.rag.dense_retriever import DenseChromaRetriever
from src.rag.schemas import (
    BackendStatus,
    RetrievalConfiguration,
    RetrievalHit,
    RetrievalRequest,
    RetrievalResponse,
    RetrievalTrace,
)

logger = logging.getLogger("rag_hybrid")

_DISALLOWED_VERIFICATION_STATUSES = [
    VerificationStatus.UNVERIFIED.value,
    VerificationStatus.DEPRECATED.value,
    "rejected",
    "deleted",
    "failed",
]
_DISALLOWED_SOURCE_TIERS = [KnowledgeSourceTier.LLM_GENERATED.value]
_DISALLOWED_RELIABILITY_LEVELS = [ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value]
_DISALLOWED_ORIGIN_CATEGORIES = [KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value]


def is_verified_evidence_metadata(meta: dict[str, Any], *, verified_only: bool = False) -> bool:
    v_status = str(meta.get("verification_status") or "").lower()
    s_tier = str(meta.get("source_tier") or "")
    rel = str(meta.get("reliability_level") or "")
    origin = str(meta.get("origin_category") or "")

    if v_status in _DISALLOWED_VERIFICATION_STATUSES:
        return False
    if verified_only and v_status != VerificationStatus.VERIFIED.value:
        return False
    if s_tier in _DISALLOWED_SOURCE_TIERS:
        return False
    if rel in _DISALLOWED_RELIABILITY_LEVELS:
        return False
    if origin in _DISALLOWED_ORIGIN_CATEGORIES:
        return False
    return True


class HybridKnowledgeRetriever:
    """
    Combines Dense ChromaDB retrieval and Pure-Python BM25 via Reciprocal Rank Fusion (RRF),
    enforcing symmetric metadata filtering, verification gating, deduplication, and source diversity.
    """

    def __init__(
        self,
        *,
        dense_retriever: DenseChromaRetriever | None = None,
        bm25_index: BM25OkapiIndex | None = None,
        config: RetrievalConfiguration | None = None,
    ) -> None:
        self.dense_retriever = dense_retriever
        self.bm25_index = bm25_index
        self.config = config or RetrievalConfiguration.from_settings()

    def _build_effective_filters(self, request: RetrievalRequest, *, verified_pass: bool = True) -> dict[str, Any]:
        filters: dict[str, Any] = dict(request.filters or {})

        if request.knowledge_types:
            filters["knowledge_type"] = [kt.value for kt in request.knowledge_types]
        if request.domains:
            filters["domain"] = [dom.value for dom in request.domains]

        if verified_pass:
            if request.verified_only or self.config.verified_only:
                filters["verification_status"] = VerificationStatus.VERIFIED.value
            else:
                filters.setdefault("verification_status", {"$nin": _DISALLOWED_VERIFICATION_STATUSES})
            filters.setdefault("source_tier", {"$nin": _DISALLOWED_SOURCE_TIERS})
            filters.setdefault("reliability_level", {"$nin": _DISALLOWED_RELIABILITY_LEVELS})
            filters.setdefault("origin_category", {"$nin": _DISALLOWED_ORIGIN_CATEGORIES})
        return filters

    def _run_dense(self, query: str, top_k: int, filters: dict[str, Any]) -> tuple[list[RetrievalHit], BackendStatus]:
        if self.dense_retriever is None:
            return [], BackendStatus(name="dense", status="unavailable", error="Dense retriever not configured.")
        return self.dense_retriever.search(query, top_k=top_k, filters=filters)

    def _run_bm25(self, query: str, top_k: int, filters: dict[str, Any]) -> tuple[list[RetrievalHit], BackendStatus]:
        t0 = time.perf_counter()
        if self.bm25_index is None:
            return [], BackendStatus(name="bm25", status="unavailable", error="BM25 index not configured.")
        if self.bm25_index.count() == 0:
            return [], BackendStatus(
                name="bm25",
                status="empty",
                candidate_count=0,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            )
        try:
            hits = self.bm25_index.search(query, top_k=top_k, filters=filters)
            latency_ms = round((time.perf_counter() - t0) * 1000, 3)
            return hits, BackendStatus(name="bm25", status="ok", candidate_count=len(hits), latency_ms=latency_ms)
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000, 3)
            logger.warning("BM25 search failed: %s", exc)
            return [], BackendStatus(
                name="bm25",
                status="error",
                candidate_count=0,
                latency_ms=latency_ms,
                error=redact_sensitive_text(str(exc)),
            )

    def _fuse_and_deduplicate(
        self,
        *,
        dense_hits: list[RetrievalHit],
        bm25_hits: list[RetrievalHit],
        method_label: str,
        final_top_k: int,
        is_verified: bool,
        query: str = "",
    ) -> tuple[list[RetrievalHit], int, int]:
        merged: dict[str, RetrievalHit] = {}
        seen_hashes: dict[str, str] = {}
        dedup_count = 0

        def _register(hit: RetrievalHit, *, is_dense: bool) -> None:
            nonlocal dedup_count
            c_hash = str(hit.metadata.get("content_hash") or "")
            key = hit.chunk_id
            if key not in merged and c_hash and c_hash in seen_hashes:
                # Fallback deduplication when chunk_id differs but normalized content_hash & text match
                existing_key = seen_hashes[c_hash]
                if merged[existing_key].content == hit.content:
                    key = existing_key
                    dedup_count += 1

            if key in merged:
                existing = merged[key]
                dedup_count += 1
                if is_dense:
                    existing.dense_rank = hit.dense_rank
                    existing.dense_distance = hit.dense_distance
                    existing.dense_similarity = hit.dense_similarity
                else:
                    existing.bm25_rank = hit.bm25_rank
                    existing.bm25_score = hit.bm25_score
            else:
                copy_hit = hit.model_copy(update={"retrieval_method": method_label, "is_verified_evidence": is_verified})
                merged[key] = copy_hit
                if c_hash:
                    seen_hashes[c_hash] = key

        for h in dense_hits:
            _register(h, is_dense=True)
        for h in bm25_hits:
            _register(h, is_dense=False)

        rrf_k = self.config.rrf_k
        w_dense = self.config.dense_weight
        w_bm25 = self.config.bm25_weight

        import re

        distinctive_ids = [
            tok.lower()
            for tok in re.findall(r"[A-Za-z0-9_-]+", query or "")
            if len(tok) >= 6 and any(c.isalpha() for c in tok) and any(c.isdigit() for c in tok)
        ]
        q_lower = (query or "").lower()
        quarter_pattern = r"\b(q[1-4])\s*[-_/]?\s*(20\d{2})\b"
        requested_quarters = set(re.findall(quarter_pattern, q_lower))
        wants_guideline = any(
            kw in q_lower
            for kw in ("brand guideline", "cẩm nang thương hiệu", "cam nang thuong hieu", "guideline", "playbook")
        )

        scored: list[RetrievalHit] = []
        for hit in merged.values():
            score = 0.0
            if hit.dense_rank is not None and w_dense > 0.0:
                score += w_dense / (rrf_k + hit.dense_rank)
            if hit.bm25_rank is not None and w_bm25 > 0.0:
                score += w_bm25 / (rrf_k + hit.bm25_rank)
            if distinctive_ids:
                content_lower = (hit.content or "").lower()
                if any(re.search(rf"(?<!\w){re.escape(ident)}(?!\w)", content_lower) for ident in distinctive_ids):
                    score += 0.05
            if requested_quarters:
                source_context = " ".join((hit.content or "", str(hit.metadata.get("source") or ""), str(hit.metadata.get("period") or "")))
                if requested_quarters.intersection(re.findall(quarter_pattern, source_context.lower())):
                    score += 0.003
            if wants_guideline:
                meta = hit.metadata or {}
                source_blob = " ".join(
                    str(meta.get(k) or "")
                    for k in ("source_id", "source_title", "title", "file_path")
                ).lower()
                if "guideline" in source_blob or "playbook" in source_blob:
                    score += 0.015
                k_type = str(hit.knowledge_type or meta.get("knowledge_type") or "").upper()
                if k_type == "BEST_PRACTICE":
                    score += 0.008
            hit.rrf_score = round(score, 8)
            hit.retrieval_method = method_label
            scored.append(hit)

        scored.sort(
            key=lambda h: (
                -(h.rrf_score or 0.0),
                h.dense_rank if h.dense_rank is not None else 10**9,
                h.bm25_rank if h.bm25_rank is not None else 10**9,
                h.chunk_id,
            )
        )

        # Enforce max_chunks_per_source diversity cap
        per_source: dict[str, int] = defaultdict(int)
        capped: list[RetrievalHit] = []
        source_capped_count = 0
        for hit in scored:
            src_key = str(hit.source_id or hit.knowledge_id or hit.chunk_id)
            if per_source[src_key] >= self.config.max_chunks_per_source:
                source_capped_count += 1
                continue
            per_source[src_key] += 1
            hit.final_rank = len(capped) + 1
            capped.append(hit)
            if len(capped) >= final_top_k:
                break

        return capped, dedup_count, source_capped_count

    def retrieve(self, request: RetrievalRequest) -> RetrievalResponse:
        t0 = time.perf_counter()
        mode = request.retrieval_mode or self.config.retrieval_mode
        final_top_k = request.top_k or self.config.final_top_k
        filters = self._build_effective_filters(request, verified_pass=True)

        dense_status = BackendStatus(name="dense", status="skipped")
        bm25_status = BackendStatus(name="bm25", status="skipped")
        dense_hits: list[RetrievalHit] = []
        bm25_hits: list[RetrievalHit] = []
        warnings: list[str] = []

        if mode in {"hybrid", "dense"}:
            dense_hits, dense_status = self._run_dense(request.query, self.config.dense_top_k, filters)
        if mode in {"hybrid", "bm25"}:
            bm25_hits, bm25_status = self._run_bm25(request.query, self.config.bm25_top_k, filters)

        dense_failed = dense_status.status in {"error", "unavailable"}
        bm25_failed = bm25_status.status in {"error", "unavailable"}

        degraded = False
        error_msg: str | None = None
        effective_method = mode

        if mode == "hybrid":
            if dense_failed and bm25_failed:
                degraded = True
                error_msg = "Both dense and BM25 retrieval backends failed or are unavailable."
                warnings.append(error_msg)
            elif dense_failed:
                degraded = True
                effective_method = "bm25_only_degraded"
                warnings.append(f"Dense backend degraded ({dense_status.status}): {dense_status.error or 'unavailable'}")
                if not self.config.allow_partial_degradation:
                    bm25_hits = []
                    error_msg = "Partial degradation disabled and dense backend unavailable."
            elif bm25_failed:
                degraded = True
                effective_method = "dense_only_degraded"
                warnings.append(f"BM25 backend degraded ({bm25_status.status}): {bm25_status.error or 'unavailable'}")
                if not self.config.allow_partial_degradation:
                    dense_hits = []
                    error_msg = "Partial degradation disabled and BM25 backend unavailable."
        elif mode == "dense" and dense_failed:
            degraded = True
            error_msg = dense_status.error or "Dense backend unavailable."
            warnings.append(error_msg)
        elif mode == "bm25" and bm25_failed:
            degraded = True
            error_msg = bm25_status.error or "BM25 backend unavailable."
            warnings.append(error_msg)

        # Defense-in-depth verification gate after backend return
        dense_hits = [h for h in dense_hits if is_verified_evidence_metadata(h.metadata, verified_only=request.verified_only or self.config.verified_only)]
        bm25_hits = [h for h in bm25_hits if is_verified_evidence_metadata(h.metadata, verified_only=request.verified_only or self.config.verified_only)]

        results, dedup_count, capped_count = self._fuse_and_deduplicate(
            dense_hits=dense_hits,
            bm25_hits=bm25_hits,
            method_label=effective_method,
            final_top_k=final_top_k,
            is_verified=True,
            query=request.query,
        )

        # If query contains a distinctive alphanumeric identifier (e.g. GoldenFlash2026) and
        # domain/type pre-filters hid the matching verified document, recover it via verified-only BM25.
        import re as _re

        ident_tokens = [
            tok.lower()
            for tok in _re.findall(r"[A-Za-z0-9_-]+", request.query or "")
            if len(tok) >= 6 and any(c.isalpha() for c in tok) and any(c.isdigit() for c in tok)
        ]
        if ident_tokens and mode in {"hybrid", "bm25"} and not bm25_failed:
            already_matched = any(
                any(ident in (h.content or "").lower() for ident in ident_tokens) for h in results
            )
            if not already_matched:
                base_verified_filters = self._build_effective_filters(
                    request.model_copy(update={"knowledge_types": None, "domains": None}),
                    verified_pass=True,
                )
                extra_bm25, _ = self._run_bm25(request.query, 3, base_verified_filters)
                matched_extra = [
                    h
                    for h in extra_bm25
                    if is_verified_evidence_metadata(h.metadata, verified_only=request.verified_only or self.config.verified_only)
                    and any(ident in (h.content or "").lower() for ident in ident_tokens)
                ]
                if matched_extra:
                    results, _, _ = self._fuse_and_deduplicate(
                        dense_hits=dense_hits,
                        bm25_hits=[*matched_extra, *bm25_hits],
                        method_label=effective_method,
                        final_top_k=final_top_k,
                        is_verified=True,
                        query=request.query,
                    )

        # Optional separate admin view for unverified/quarantined items (never mixed into `results`)
        unverified_admin_results: list[RetrievalHit] = []
        if request.include_unverified_admin and error_msg is None:
            admin_filters = self._build_effective_filters(request, verified_pass=False)
            d_adm, _ = self._run_dense(request.query, self.config.dense_top_k, admin_filters) if mode in {"hybrid", "dense"} else ([], dense_status)
            b_adm, _ = self._run_bm25(request.query, self.config.bm25_top_k, admin_filters) if mode in {"hybrid", "bm25"} else ([], bm25_status)
            d_nonv = [h for h in d_adm if not is_verified_evidence_metadata(h.metadata)]
            b_nonv = [h for h in b_adm if not is_verified_evidence_metadata(h.metadata)]
            unverified_admin_results, _, _ = self._fuse_and_deduplicate(
                dense_hits=d_nonv,
                bm25_hits=b_nonv,
                method_label=f"{effective_method}_unverified_admin",
                final_top_k=final_top_k,
                is_verified=False,
            )

        duration_ms = round((time.perf_counter() - t0) * 1000, 3)
        trace = RetrievalTrace(
            query_classification="hybrid_retrieval",
            selected_knowledge_types=[kt.value for kt in request.knowledge_types],
            selected_domains=[d.value for d in request.domains],
            dense_status=dense_status,
            bm25_status=bm25_status,
            candidate_counts={"dense": len(dense_hits), "bm25": len(bm25_hits)},
            applied_filters=filters,
            deduplicated_count=dedup_count,
            source_capped_count=capped_count,
            fusion_ranks=[
                {
                    "chunk_id": h.chunk_id,
                    "final_rank": h.final_rank,
                    "dense_rank": h.dense_rank,
                    "bm25_rank": h.bm25_rank,
                    "rrf_score": h.rrf_score,
                }
                for h in results
            ],
            final_result_ids=[h.chunk_id for h in results],
            execution_duration_ms=duration_ms,
        )

        return RetrievalResponse(
            query=request.query,
            retrieval_mode=mode,
            results=results,
            unverified_admin_results=unverified_admin_results,
            total_results=len(results),
            applied_filters=filters,
            retrieval_trace=trace,
            backend_status={"dense": dense_status, "bm25": bm25_status},
            warnings=warnings,
            degraded=degraded,
            error=error_msg,
        )
