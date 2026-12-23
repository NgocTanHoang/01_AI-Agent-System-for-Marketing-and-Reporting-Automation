from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from src.config import DATA_DIR, load_pipeline_settings
from src.core.knowledge.registry import MarketingDomainIntelligenceLayer
from src.core.knowledge.taxonomy import KnowledgeType, MarketingDomain
from src.rag.abstention import AbstentionStatus
from src.rag.context_budget import AGENT_KNOWLEDGE_SCOPES, ContextBudgetManager
from src.rag.dense_retriever import select_dense_index
from src.rag.schemas import RetrievalHit, RetrievalMode, RetrievalRequest
from src.rag.service import KnowledgeRAGService

logger = logging.getLogger("rag_runtime_adapter")


def resolve_rag_v2_enabled(
    override: bool | None = None,
    settings: dict[str, Any] | None = None,
) -> bool:
    """
    Single centralized feature-flag resolver:
    1. Explicit override parameter
    2. Environment variable RAG_V2_ENABLED
    3. settings['retrieval']['rag_v2_enabled']
    4. Default False
    """
    if override is not None:
        return bool(override)
    env_val = os.getenv("RAG_V2_ENABLED")
    if env_val is not None and env_val.strip() != "":
        return env_val.strip().lower() in {"1", "true", "yes", "on"}
    cfg = settings if settings is not None else load_pipeline_settings()
    return bool((cfg.get("retrieval") or {}).get("rag_v2_enabled", False))


class UnifiedRetrievalBundle(BaseModel):
    engine: Literal["rag_v1", "rag_v2"]
    formatted_context: str = ""
    citations: list[dict[str, Any]] = Field(default_factory=list)
    invalid_citations: list[dict[str, Any]] = Field(default_factory=list)
    abstention: dict[str, Any] | None = None
    retrieval_trace: dict[str, Any] | None = None
    degraded: bool = False
    warnings: list[str] = Field(default_factory=list)
    estimated_tokens: int = 0


class RetrievalGateway:
    """
    Centralized runtime adapter coordinating legacy RAG v1 (BrandKnowledgeDB)
    and RAG v2 (KnowledgeRAGService + ContextBudgetManager).
    Lazy-initializes KnowledgeRAGService ONLY when rag_v2_enabled=True so
    production RAG v1 runs never create data/knowledge_lifecycle.db.
    """

    def __init__(
        self,
        *,
        rag_v2_enabled: bool | None = None,
        settings: dict[str, Any] | None = None,
        rag_service: KnowledgeRAGService | None = None,
        lifecycle_db_path: str | Path | None = None,
        chroma_db_path: str | Path | None = None,
        bm25_index_path: str | Path | None = None,
        collection_name: str | None = None,
        embedding_fn: Any | None = None,
        knowledge_layer: MarketingDomainIntelligenceLayer | None = None,
        legacy_vector_db_getter: Callable[[], Any] | None = None,
    ) -> None:
        self._override = rag_v2_enabled
        self._settings = settings
        self._rag_service = rag_service
        self._lifecycle_db_path = Path(lifecycle_db_path) if lifecycle_db_path is not None else None
        self._chroma_db_path = Path(chroma_db_path) if chroma_db_path is not None else None
        self._bm25_index_path = Path(bm25_index_path) if bm25_index_path is not None else None
        self._collection_name = collection_name
        self._embedding_fn = embedding_fn
        self._knowledge_layer = knowledge_layer
        self._legacy_vector_db_getter = legacy_vector_db_getter
        self._budget_manager = ContextBudgetManager()

    def is_rag_v2_enabled(self) -> bool:
        return resolve_rag_v2_enabled(override=self._override, settings=self._settings)

    def set_enabled(self, enabled: bool) -> None:
        self._override = enabled

    def preferred_tool_name(self) -> str:
        return "knowledge_search" if self.is_rag_v2_enabled() else "vector_search"

    def _select_dense(self) -> tuple[Any, str, str]:
        cfg = self._settings if self._settings is not None else load_pipeline_settings()
        retrieval = cfg.get("retrieval") or {}
        collection = self._collection_name or str(retrieval.get("collection_name") or "marketing_knowledge_v2")
        if self._embedding_fn is not None:
            return self._embedding_fn, collection, "custom"
        return select_dense_index(retrieval, collection)

    def storage_paths(self, data_dir: Path = DATA_DIR) -> tuple[Path, Path, Path, str]:
        if self._rag_service is not None:
            service = self._rag_service
            return service.store.db_path, service.chroma_db_path, service.bm25_index_path, service.collection_name
        cfg = self._settings if self._settings is not None else load_pipeline_settings()
        ret_cfg = cfg.get("retrieval") or {}
        chroma = self._chroma_db_path or (data_dir / "chromadb")
        return (
            self._lifecycle_db_path or (data_dir / "knowledge_lifecycle.db"),
            chroma,
            self._bm25_index_path or (chroma / str(ret_cfg.get("bm25_index_filename") or "bm25_index_v2.json")),
            self._select_dense()[1],
        )

    def create_rag_service(self, data_dir: Path = DATA_DIR) -> KnowledgeRAGService:
        lifecycle, chroma, bm25, collection = self.storage_paths(data_dir)
        if self._rag_service is not None:
            return self._rag_service
        return KnowledgeRAGService(
            lifecycle_db_path=lifecycle,
            chroma_db_path=chroma,
            bm25_index_path=bm25,
            collection_name=collection,
            embedding_fn=self._select_dense()[0],
            knowledge_layer=self._knowledge_layer,
        )

    def _get_rag_service(self) -> KnowledgeRAGService:
        if self._rag_service is None:
            self._rag_service = self.create_rag_service()
        return self._rag_service

    def is_available(self) -> bool:
        if not self.is_rag_v2_enabled():
            if self._legacy_vector_db_getter is not None:
                db = self._legacy_vector_db_getter()
                return db is not None and db.count() > 0
            return False
        service = self._get_rag_service()
        has_bm25 = service.bm25_index_path.exists()
        has_chroma = service.chroma_db_path.exists()
        has_registry = service.knowledge_layer.count() > 0
        return has_bm25 or has_chroma or has_registry

    @staticmethod
    def _coerce_knowledge_types(raw: list[str | KnowledgeType] | None) -> list[KnowledgeType]:
        if not raw:
            return []
        out: list[KnowledgeType] = []
        for item in raw:
            if isinstance(item, KnowledgeType):
                out.append(item)
            else:
                out.append(KnowledgeType(str(item)))
        return out

    @staticmethod
    def _coerce_domains(raw: list[str | MarketingDomain] | None) -> list[MarketingDomain]:
        if not raw:
            return []
        out: list[MarketingDomain] = []
        for item in raw:
            if isinstance(item, MarketingDomain):
                out.append(item)
            else:
                out.append(MarketingDomain(str(item)))
        return out

    def retrieve(
        self,
        query: str,
        *,
        knowledge_types: list[str | KnowledgeType] | None = None,
        domains: list[str | MarketingDomain] | None = None,
        retrieval_mode: RetrievalMode | None = None,
        is_simple_lookup: bool = False,
        available_data_fields: list[str] | None = None,
        benchmark_context: dict[str, str] | None = None,
        claims: list[str] | None = None,
        top_k: int | None = None,
        max_tokens: int = 1200,
        where: dict[str, Any] | None = None,
        score_threshold: float = 0.75,
        ensure_fresh: bool = False,
    ) -> UnifiedRetrievalBundle:
        if not self.is_rag_v2_enabled():
            if self._legacy_vector_db_getter is None:
                return UnifiedRetrievalBundle(
                    engine="rag_v1",
                    formatted_context="",
                    degraded=True,
                    warnings=["Legacy Vector DB getter is not configured."],
                )
            db = self._legacy_vector_db_getter()
            if db is None:
                return UnifiedRetrievalBundle(
                    engine="rag_v1",
                    formatted_context="",
                    degraded=True,
                    warnings=["Legacy Vector DB is not initialized."],
                )
            if ensure_fresh and hasattr(db, "ensure_brand_knowledge_fresh"):
                db.ensure_brand_knowledge_fresh()
            raw_text = str(
                db.search(
                    query,
                    n_results=min(max(top_k if top_k is not None else 5, 1), 10),
                    score_threshold=score_threshold,
                    where=where,
                )
                or ""
            )
            return UnifiedRetrievalBundle(engine="rag_v1", formatted_context=raw_text)

        cfg = self._settings if self._settings is not None else load_pipeline_settings()
        ret_cfg = cfg.get("retrieval") or {}
        mode: RetrievalMode = retrieval_mode or ret_cfg.get("retrieval_mode", "hybrid")

        try:
            service = self._get_rag_service()
            request = RetrievalRequest(
                query=query,
                retrieval_mode=mode,
                knowledge_types=self._coerce_knowledge_types(knowledge_types),
                domains=self._coerce_domains(domains),
                top_k=top_k if top_k is not None else int(ret_cfg.get("final_top_k", 5)),
                is_simple_lookup=is_simple_lookup,
                available_data_fields=available_data_fields,
                benchmark_context=dict(benchmark_context or {}),
            )
            grounded, trace_resp = service.query_grounded_with_trace(
                request,
                claims=claims,
                rag_v2_enabled=True,
            )
        except Exception as exc:
            logger.warning("RAG v2 retrieval failed safely with bounded abstention: %s", exc)
            return UnifiedRetrievalBundle(
                engine="rag_v2",
                formatted_context="",
                abstention={
                    "status": AbstentionStatus.INSUFFICIENT_EVIDENCE.value,
                    "can_answer": False,
                    "reason_codes": ["RETRIEVAL_BACKEND_UNAVAILABLE"],
                    "missing_information": [f"RAG v2 backend unavailable: {exc}"],
                    "recommended_next_action": "Bootstrap or repair marketing_knowledge_v2 and bm25_index_v2.json before answering.",
                },
                retrieval_trace={"engine": "rag_v2", "degraded": True, "retrieval_mode": mode},
                degraded=True,
                warnings=[f"RAG v2 backend failure: {exc}"],
            )

        hits: list[RetrievalHit] = list(trace_resp.results) if trace_resp else []
        if os.getenv("ENABLE_MOCK_LLM", "true").strip().lower() not in {"1", "true", "yes", "on"}:
            q_low = (query or "").lower()
            if "mock_" not in q_low and "golden_test_" not in q_low:
                hits = [
                    h
                    for h in hits
                    if not any(
                        marker in " ".join(
                            str(v or "")
                            for v in (
                                h.source_id,
                                h.knowledge_id,
                                (h.metadata or {}).get("source_id"),
                                (h.metadata or {}).get("source_title"),
                                (h.metadata or {}).get("title"),
                                (h.metadata or {}).get("file_path"),
                            )
                        ).lower()
                        for marker in ("mock_", "golden_test_")
                    )
                ]
        budgeted = self._budget_manager.pack(hits, list(grounded.citations), max_tokens=max_tokens)

        abst_dict = grounded.abstention.model_dump(mode="json") if grounded.abstention else None
        trace_dict: dict[str, Any] | None = None
        if trace_resp is not None:
            t = trace_resp.retrieval_trace
            trace_dict = {
                "engine": "rag_v2",
                "retrieval_mode": trace_resp.retrieval_mode,
                "embedding_backend": self._select_dense()[2],
                "query_classification": t.query_classification,
                "selected_knowledge_types": list(t.selected_knowledge_types),
                "selected_domains": list(t.selected_domains),
                "candidate_counts": dict(t.candidate_counts),
                "execution_duration_ms": t.execution_duration_ms,
                "degraded": trace_resp.degraded,
                "warnings": list(trace_resp.warnings),
            }

        invalid_cits = [ic.model_dump(mode="json") for ic in grounded.invalid_citations]
        degraded = bool(trace_resp.degraded) if trace_resp else False
        warnings = list(trace_resp.warnings) if trace_resp else []

        # Bounded failure check: if both non-registry backends unavailable and no verified hits returned
        if trace_resp is not None and not hits:
            statuses = trace_resp.backend_status or {}
            dense_down = "dense" in statuses and statuses["dense"].status in {"unavailable", "error"}
            bm25_down = "bm25" in statuses and statuses["bm25"].status in {"unavailable", "error"}
            if dense_down and bm25_down:
                degraded = True
                if abst_dict is not None:
                    codes = list(abst_dict.get("reason_codes") or [])
                    if "RETRIEVAL_BACKEND_UNAVAILABLE" not in codes:
                        codes.insert(0, "RETRIEVAL_BACKEND_UNAVAILABLE")
                    abst_dict["reason_codes"] = codes
                    abst_dict["can_answer"] = False

        return UnifiedRetrievalBundle(
            engine="rag_v2",
            formatted_context=budgeted.formatted_context,
            citations=budgeted.included_citations,
            invalid_citations=invalid_cits,
            abstention=abst_dict,
            retrieval_trace=trace_dict,
            degraded=degraded,
            warnings=warnings,
            estimated_tokens=budgeted.estimated_tokens,
        )

    def retrieve_for_agent(
        self,
        agent_name: str,
        query: str,
        *,
        is_simple_lookup: bool = False,
        available_data_fields: list[str] | None = None,
        benchmark_context: dict[str, str] | None = None,
    ) -> UnifiedRetrievalBundle:
        scope = AGENT_KNOWLEDGE_SCOPES.get(agent_name)
        if scope is None:
            return self.retrieve(
                query,
                is_simple_lookup=is_simple_lookup,
                available_data_fields=available_data_fields,
                benchmark_context=benchmark_context,
            )
        return self.retrieve(
            query,
            knowledge_types=list(scope["knowledge_types"]),
            is_simple_lookup=is_simple_lookup,
            available_data_fields=available_data_fields,
            benchmark_context=benchmark_context,
            max_tokens=int(scope["max_tokens"]),
        )

    def verify_agent_claims(
        self,
        query: str,
        claims: list[str],
        *,
        retrieval_mode: RetrievalMode | None = None,
        knowledge_types: list[str | KnowledgeType] | None = None,
    ) -> UnifiedRetrievalBundle:
        clean_claims = [c.strip() for c in claims if str(c or "").strip()]
        if not self.is_rag_v2_enabled():
            return UnifiedRetrievalBundle(engine="rag_v1")
        if not clean_claims:
            return UnifiedRetrievalBundle(engine="rag_v2")
        return self.retrieve(
            query,
            knowledge_types=knowledge_types,
            retrieval_mode=retrieval_mode,
            claims=clean_claims,
        )
