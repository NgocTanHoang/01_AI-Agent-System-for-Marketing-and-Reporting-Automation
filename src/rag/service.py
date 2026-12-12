from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from src.config import DATA_DIR, load_pipeline_settings
from src.core.knowledge.registry import MarketingDomainIntelligenceLayer
from src.rag.abstention import AbstentionDecision, AbstentionEvaluator, AbstentionStatus
from src.rag.bm25 import BM25OkapiIndex
from src.rag.citations import (
    CitationBuilder,
    CitationValidator,
    ClaimRecord,
    GroundedAnswer,
)
from src.rag.dense_retriever import DenseChromaRetriever
from src.rag.domain_router import SpecializedKnowledgeRouter
from src.rag.hybrid_retriever import HybridKnowledgeRetriever
from src.rag.index_sync import DriftReport, KnowledgeIndexSynchronizer, SyncReport
from src.rag.lifecycle import KnowledgeLifecycleService
from src.rag.lifecycle_store import (
    AuditLogEntry,
    CanonicalKnowledgeStore,
    KnowledgeSourceRecord,
    KnowledgeVersionRecord,
)
from src.rag.schemas import KnowledgeChunk, RetrievalConfiguration, RetrievalRequest, RetrievalResponse
from src.vector_db import SimpleHashEmbeddingFunction

logger = logging.getLogger("rag_service")


class KnowledgeRAGService:
    """
    Modular Monolith Service Layer integrating Lifecycle, Index Sync, Hybrid/Specialized Retrieval,
    Evidence-Grounded Citations, and Abstention Evaluation.
    """

    def __init__(
        self,
        *,
        lifecycle_db_path: str | Path | None = None,
        chroma_db_path: str | Path | None = None,
        bm25_index_path: str | Path | None = None,
        collection_name: str = "marketing_knowledge_v2",
        embedding_fn: Any | None = None,
        knowledge_layer: MarketingDomainIntelligenceLayer | None = None,
        retrieval_config: RetrievalConfiguration | None = None,
    ) -> None:
        self.chroma_db_path = Path(chroma_db_path) if chroma_db_path is not None else (DATA_DIR / "chromadb")
        self.bm25_index_path = Path(bm25_index_path) if bm25_index_path is not None else (self.chroma_db_path / "bm25_index_v2.json")
        self.collection_name = collection_name
        self.embedding_fn = embedding_fn or SimpleHashEmbeddingFunction()
        self.knowledge_layer = knowledge_layer or MarketingDomainIntelligenceLayer()
        self.retrieval_config = retrieval_config
        self._dense_retriever: DenseChromaRetriever | None = None
        self._cached_bm25: BM25OkapiIndex | None = None
        self._cached_bm25_stat: tuple[int, int] | None = None

        self.store = CanonicalKnowledgeStore(lifecycle_db_path)
        self.synchronizer = KnowledgeIndexSynchronizer(
            store=self.store,
            chroma_db_path=self.chroma_db_path,
            bm25_index_path=self.bm25_index_path,
            collection_name=self.collection_name,
            embedding_fn=self.embedding_fn,
        )
        self.lifecycle = KnowledgeLifecycleService(self.store, synchronizer=self.synchronizer)
        self.citation_validator = CitationValidator()
        self.abstention_evaluator = AbstentionEvaluator(self.knowledge_layer)

    def _get_bm25_index(self) -> BM25OkapiIndex:
        if not self.bm25_index_path.exists():
            self._cached_bm25 = None
            self._cached_bm25_stat = None
            return BM25OkapiIndex()
        st = self.bm25_index_path.stat()
        sig = (st.st_mtime_ns, st.st_size)
        if self._cached_bm25 is None or self._cached_bm25_stat != sig:
            self._cached_bm25 = BM25OkapiIndex.load(self.bm25_index_path)
            self._cached_bm25_stat = sig
        return self._cached_bm25

    def _build_router(self) -> SpecializedKnowledgeRouter:
        if self._dense_retriever is None:
            self._dense_retriever = DenseChromaRetriever(
                db_path=self.chroma_db_path,
                collection_name=self.collection_name,
                embedding_fn=self.embedding_fn,
            )
        bm25 = self._get_bm25_index()
        hybrid = HybridKnowledgeRetriever(
            dense_retriever=self._dense_retriever,
            bm25_index=bm25,
            config=self.retrieval_config,
        )
        return SpecializedKnowledgeRouter(knowledge_layer=self.knowledge_layer, hybrid_retriever=hybrid)

    @staticmethod
    def is_rag_v2_enabled(override: bool | None = None) -> bool:
        if override is not None:
            return bool(override)
        settings = load_pipeline_settings()
        return bool((settings.get("retrieval") or {}).get("rag_v2_enabled", False))

    @staticmethod
    def _decompose_claims(answer_text: str) -> list[str]:
        claims: list[str] = []
        for raw_line in (answer_text or "").splitlines():
            line = re.sub(r"^\s*[-*•\d.)]+\s*", "", raw_line).strip()
            if not line:
                continue
            for part in re.split(r"(?<=[.!?])\s+", line):
                cleaned = part.strip()
                if cleaned:
                    claims.append(cleaned)
        return claims

    @staticmethod
    def _select_candidate_citations(
        claim_text: str,
        citations: list[Any],
        chunk_store: dict[str, dict[str, Any]],
    ) -> list[str]:
        matched: list[tuple[float, str]] = []
        for cit in citations:
            stored = chunk_store.get(cit.chunk_id)
            if stored is None:
                continue
            ev_text = str(stored.get("text") or stored.get("content") or "")
            ok, _, coverage, _ = CitationValidator.evaluate_claim_grounding(claim_text, ev_text)
            if ok:
                matched.append((coverage, cit.citation_id))
        return [max(matched, key=lambda match: match[0])[1]] if matched else []

    def query_grounded(
        self,
        request: RetrievalRequest,
        *,
        claims: list[str] | None = None,
        answer_text: str | None = None,
        rag_v2_enabled: bool | None = None,
    ) -> GroundedAnswer:
        answer, _ = self.query_grounded_with_trace(
            request,
            claims=claims,
            answer_text=answer_text,
            rag_v2_enabled=rag_v2_enabled,
        )
        return answer

    def query_grounded_with_trace(
        self,
        request: RetrievalRequest,
        *,
        claims: list[str] | None = None,
        answer_text: str | None = None,
        rag_v2_enabled: bool | None = None,
    ) -> tuple[GroundedAnswer, RetrievalResponse | None]:
        if not self.is_rag_v2_enabled(rag_v2_enabled):
            decision = AbstentionDecision(
                status=AbstentionStatus.INSUFFICIENT_EVIDENCE,
                can_answer=False,
                reason_codes=["RAG_V2_DISABLED"],
                recommended_next_action="RAG v2 is disabled by configuration; use legacy RAG v1 or enable rag_v2_enabled in an isolated test.",
            )
            return (
                GroundedAnswer(
                    answer="RAG v2 is disabled (rag_v2_enabled=False).",
                    limitations=["RAG v2 grounded retrieval is inactive."],
                    abstention=decision,
                ),
                None,
            )

        router = self._build_router()
        retrieval_resp: RetrievalResponse = router.retrieve(request)

        # Defense-in-depth: for non-registry hybrid hits, enforce canonical PUBLISHED & non-deleted status
        filtered_hits = []
        for hit in retrieval_resp.results:
            if hit.source_id == "knowledge_registry":
                filtered_hits.append(hit)
            else:
                filtered_hits.extend(self.synchronizer.filter_authorized_hits([hit]))
        retrieval_resp.results = filtered_hits
        retrieval_resp.total_results = len(filtered_hits)

        evidence_hits = (
            CitationBuilder.select_relevant_hits(request.query, filtered_hits)
            if claims is None and answer_text is None else filtered_hits
        )
        citations = CitationBuilder.from_retrieval_hits(evidence_hits)

        # Build validation store merging canonical chunks and verified registry records
        chunk_store = self.store.build_chunk_lookup(include_historical=True)
        for hit in filtered_hits:
            if hit.source_id == "knowledge_registry" and hit.chunk_id not in chunk_store:
                chunk_store[hit.chunk_id] = {
                    "source_id": "knowledge_registry",
                    "text": hit.content,
                    "version": str((hit.metadata or {}).get("version") or "1.0.0"),
                    "verification_status": str(hit.verification_status or "verified"),
                    "lifecycle_status": "PUBLISHED",
                    "is_deleted": False,
                    "source_tier": str((hit.metadata or {}).get("source_tier") or ""),
                    "origin_category": str((hit.metadata or {}).get("origin_category") or ""),
                    "reliability_level": str(hit.reliability_level or ""),
                    "metadata": hit.metadata,
                }

        if claims is not None:
            raw_claims = list(claims)
            claim_records = [
                ClaimRecord(
                    claim_id=f"claim_{idx}",
                    text=text,
                    citation_ids=self._select_candidate_citations(text, citations, chunk_store),
                )
                for idx, text in enumerate(raw_claims, start=1)
            ]
        elif answer_text is not None:
            raw_claims = self._decompose_claims(answer_text)
            claim_records = [
                ClaimRecord(
                    claim_id=f"claim_{idx}",
                    text=text,
                    citation_ids=self._select_candidate_citations(text, citations, chunk_store),
                )
                for idx, text in enumerate(raw_claims, start=1)
            ]
        else:
            claim_records = [
                ClaimRecord(
                    claim_id=f"claim_{idx}",
                    text=hit.content,
                    citation_ids=[cit.citation_id],
                )
                for idx, (hit, cit) in enumerate(zip(evidence_hits, citations), start=1)
            ]

        validation = self.citation_validator.validate(
            citations=citations,
            chunk_store=chunk_store,
            claims=claim_records,
        )
        decision = self.abstention_evaluator.evaluate(
            query=request.query,
            retrieval_response=retrieval_resp,
            validation_summary=validation,
        )

        supported_ids = {
            citation_id
            for claim in validation.claims if claim.supported
            for citation_id in claim.citation_ids
        }
        response_citations = [cit for cit in validation.valid_citations if cit.citation_id in supported_ids]
        supported_chunks = {cit.chunk_id for cit in response_citations}
        supporting_evidence = [h.content for h in filtered_hits if h.chunk_id in supported_chunks]
        if decision.can_answer:
            resolved_answer = (
                "\n".join(f"- {c.text}" for c in validation.claims if c.supported)
                if validation.claims
                else "\n".join(f"- {ev}" for ev in supporting_evidence)
            )
        else:
            resolved_answer = f"Abstained ({decision.status.value}): {decision.recommended_next_action}"

        return (
            GroundedAnswer(
                answer=resolved_answer,
                claims=validation.claims,
                citations=response_citations,
                invalid_citations=validation.invalid_citations,
                supporting_evidence=supporting_evidence,
                unsupported_claims=validation.unsupported_claims,
                assumptions=[],
                limitations=decision.missing_information + retrieval_resp.warnings,
                abstention=decision,
            ),
            retrieval_resp,
        )

    # Lifecycle & sync service-layer operations
    def create_source(self, **kwargs: Any) -> KnowledgeSourceRecord:
        return self.lifecycle.create_source(**kwargs)

    def submit_for_review(self, source_id: str, *, actor: str, reason: str = "Submitted") -> KnowledgeSourceRecord:
        return self.lifecycle.submit_for_review(source_id, actor=actor, reason=reason)

    def verify_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self.lifecycle.verify_source(source_id, actor=actor, reason=reason)

    def publish_source(self, source_id: str, *, actor: str, reason: str = "Published") -> KnowledgeSourceRecord:
        return self.lifecycle.publish_source(source_id, actor=actor, reason=reason)

    def update_source(self, source_id: str, **kwargs: Any) -> KnowledgeSourceRecord:
        return self.lifecycle.update_source(source_id, **kwargs)

    def deprecate_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self.lifecycle.deprecate_source(source_id, actor=actor, reason=reason)

    def archive_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self.lifecycle.archive_source(source_id, actor=actor, reason=reason)

    def soft_delete_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self.lifecycle.soft_delete_source(source_id, actor=actor, reason=reason)

    def restore_source(self, source_id: str, *, actor: str, reason: str = "Restored") -> KnowledgeSourceRecord:
        return self.lifecycle.restore_source(source_id, actor=actor, reason=reason)

    def restore_version(self, source_id: str, **kwargs: Any) -> KnowledgeSourceRecord:
        return self.lifecycle.restore_version(source_id, **kwargs)

    def create_human_verified_derivative(self, source_id: str, **kwargs: Any) -> KnowledgeSourceRecord:
        return self.lifecycle.create_human_verified_derivative(source_id, **kwargs)

    def list_versions(self, source_id: str) -> list[KnowledgeVersionRecord]:
        return self.lifecycle.list_versions(source_id)

    def get_audit_logs(self, source_id: str | None = None) -> list[AuditLogEntry]:
        return self.lifecycle.get_audit_logs(source_id=source_id)

    def detect_drift(self) -> DriftReport:
        return self.synchronizer.detect_drift()

    def reconcile_indexes(self) -> SyncReport:
        return self.synchronizer.reconcile()

    def rebuild_indexes(self) -> SyncReport:
        return self.synchronizer.rebuild_all()
