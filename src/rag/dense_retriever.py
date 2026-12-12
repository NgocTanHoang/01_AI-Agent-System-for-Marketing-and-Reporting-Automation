from __future__ import annotations

import logging
import time
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

import chromadb

from src.config import DATA_DIR
from src.core.utils.state_manager import redact_sensitive_text
from src.rag.schemas import BackendStatus, RetrievalHit
from src.vector_db import SimpleHashEmbeddingFunction

logger = logging.getLogger("rag_dense")

_PROTECTED_LEGACY_COLLECTIONS = frozenset({"brand_knowledge", "good_reports"})
DEFAULT_SEMANTIC_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@lru_cache(maxsize=4)
def _resolve_embedding(backend: str, model: str, allow_download: bool) -> tuple[Any, str]:
    if backend == "hash":
        return SimpleHashEmbeddingFunction(), "hash"
    if backend != "sentence_transformer":
        raise ValueError(f"Unsupported dense embedding backend: {backend}")
    try:
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

        return SentenceTransformerEmbeddingFunction(
            model_name=model, local_files_only=not allow_download,
        ), "sentence_transformer"
    except (ImportError, OSError, RuntimeError, ValueError):
        logger.warning("Sentence Transformer unavailable. Using the existing hash index.")
        return SimpleHashEmbeddingFunction(), "hash"


def select_dense_index(retrieval: dict[str, Any], base_collection: str) -> tuple[Any, str, str]:
    """Resolve one embedding space for both indexing and querying."""
    if base_collection in _PROTECTED_LEGACY_COLLECTIONS:
        raise ValueError(f"Cannot use protected legacy collection '{base_collection}' for RAG v2.")
    model = str(retrieval.get("embedding_model") or DEFAULT_SEMANTIC_MODEL)
    embedding, backend = _resolve_embedding(
        str(retrieval.get("embedding_backend", "hash")), model, retrieval.get("embedding_allow_download") is True,
    )
    if backend == "hash":
        return embedding, base_collection, backend
    suffix = sha256(model.encode("utf-8")).hexdigest()[:12]
    return embedding, f"{base_collection[:47]}_st_{suffix}", backend


class DenseChromaRetriever:
    """
    Read-only ChromaDB adapter for `marketing_knowledge_v2`.
    Never creates missing collections automatically and never modifies legacy collections.
    """

    DEFAULT_COLLECTION_NAME = "marketing_knowledge_v2"

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        collection_name: str = DEFAULT_COLLECTION_NAME,
        embedding_fn: Any | None = None,
    ) -> None:
        if collection_name in _PROTECTED_LEGACY_COLLECTIONS:
            raise ValueError(
                f"DenseChromaRetriever cannot target protected legacy collection '{collection_name}'."
            )
        self.db_path = Path(db_path) if db_path is not None else (DATA_DIR / "chromadb")
        self.collection_name = collection_name
        self.embedding_fn = embedding_fn or SimpleHashEmbeddingFunction()

    @staticmethod
    def build_chroma_where(filters: dict[str, Any] | None) -> dict[str, Any] | None:
        if not filters:
            return None
        clauses: list[dict[str, Any]] = []
        for key, value in filters.items():
            if key == "$and" and isinstance(value, list):
                clauses.extend(item for item in value if isinstance(item, dict))
                continue
            if isinstance(value, dict):
                clauses.append({key: value})
            elif isinstance(value, (list, tuple, set)):
                vals = list(value)
                if len(vals) == 1:
                    clauses.append({key: vals[0]})
                elif vals:
                    clauses.append({key: {"$in": vals}})
            else:
                clauses.append({key: value})

        if not clauses:
            return None
        if len(clauses) == 1:
            return clauses[0]
        return {"$and": clauses}

    def _get_existing_collection(self) -> tuple[Any | None, BackendStatus]:
        t0 = time.perf_counter()
        if not self.db_path.exists():
            return None, BackendStatus(
                name="dense",
                status="unavailable",
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                error=f"ChromaDB directory not found: '{self.db_path}'",
            )
        try:
            client = chromadb.PersistentClient(path=str(self.db_path))
            names = {col.name for col in client.list_collections()}
            if self.collection_name not in names:
                return None, BackendStatus(
                    name="dense",
                    status="unavailable",
                    latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                    error=f"Collection '{self.collection_name}' is not initialized yet.",
                )
            collection = client.get_collection(
                name=self.collection_name,
                embedding_function=self.embedding_fn,
            )
            doc_count = collection.count()
            if doc_count == 0:
                return collection, BackendStatus(
                    name="dense",
                    status="empty",
                    candidate_count=0,
                    latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                )
            return collection, BackendStatus(
                name="dense",
                status="ok",
                candidate_count=doc_count,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            )
        except Exception as exc:
            logger.warning("DenseChromaRetriever availability check error: %s", exc)
            return None, BackendStatus(
                name="dense",
                status="error",
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                error=redact_sensitive_text(str(exc)),
            )

    def check_availability(self) -> BackendStatus:
        _, status = self._get_existing_collection()
        return status

    def search(
        self,
        query: str,
        *,
        top_k: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> tuple[list[RetrievalHit], BackendStatus]:
        t0 = time.perf_counter()
        if not query or not query.strip() or top_k <= 0:
            return [], BackendStatus(name="dense", status="ok", candidate_count=0, latency_ms=0.0)

        collection, status = self._get_existing_collection()
        if collection is None or status.status in {"unavailable", "empty", "error"}:
            return [], status

        try:
            total_docs = collection.count()
            n_results = min(top_k, total_docs)
            if n_results <= 0:
                return [], BackendStatus(
                    name="dense",
                    status="empty",
                    candidate_count=0,
                    latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                )

            query_kwargs: dict[str, Any] = {
                "query_texts": [query],
                "n_results": n_results,
                "include": ["documents", "metadatas", "distances"],
            }
            where_clause = self.build_chroma_where(filters)
            if where_clause is not None:
                query_kwargs["where"] = where_clause

            raw = collection.query(**query_kwargs)
            ids = (raw.get("ids") or [[]])[0]
            docs = (raw.get("documents") or [[]])[0]
            metas = (raw.get("metadatas") or [[]])[0]
            dists = (raw.get("distances") or [[]])[0]

            hits: list[RetrievalHit] = []
            for rank, (doc_id, content, meta, dist) in enumerate(zip(ids, docs, metas, dists), start=1):
                meta_dict = dict(meta or {})
                raw_distance = float(dist) if dist is not None else 0.0
                # Similarity score is bounded (0, 1] and explicitly separate from distance, BM25, and RRF scores.
                similarity = round(1.0 / (1.0 + max(raw_distance, 0.0)), 6)
                chunk_id = str(meta_dict.get("chunk_id") or doc_id)
                hits.append(
                    RetrievalHit(
                        document_id=str(doc_id),
                        knowledge_id=meta_dict.get("knowledge_id"),
                        source_id=meta_dict.get("source_id"),
                        chunk_id=chunk_id,
                        knowledge_type=meta_dict.get("knowledge_type"),
                        domain=meta_dict.get("domain"),
                        category=meta_dict.get("category"),
                        content=str(content or ""),
                        metadata=meta_dict,
                        dense_rank=rank,
                        dense_distance=round(raw_distance, 6),
                        dense_similarity=similarity,
                        final_rank=rank,
                        retrieval_method="dense",
                        verification_status=meta_dict.get("verification_status"),
                        reliability_level=meta_dict.get("reliability_level"),
                    )
                )
            latency_ms = round((time.perf_counter() - t0) * 1000, 3)
            return hits, BackendStatus(name="dense", status="ok", candidate_count=len(hits), latency_ms=latency_ms)
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000, 3)
            logger.warning("DenseChromaRetriever query failed: %s", exc)
            return [], BackendStatus(
                name="dense",
                status="error",
                candidate_count=0,
                latency_ms=latency_ms,
                error=redact_sensitive_text(str(exc)),
            )
