from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import chromadb
from pydantic import BaseModel, Field

from src.core.utils.state_manager import redact_sensitive_text
from src.rag.bm25 import BM25OkapiIndex
from src.rag.lifecycle_store import CanonicalKnowledgeStore, IndexSyncRecord, LifecycleStatus, SyncStatus
from src.rag.schemas import RetrievalHit
from src.vector_db import SimpleHashEmbeddingFunction

logger = logging.getLogger("rag_index_sync")

_PROTECTED_LEGACY_COLLECTIONS = frozenset({"brand_knowledge", "good_reports"})


class DriftReport(BaseModel):
    expected_chunk_count: int = 0
    dense_chunk_count: int = 0
    bm25_chunk_count: int = 0
    missing_in_dense: list[str] = Field(default_factory=list)
    orphan_in_dense: list[str] = Field(default_factory=list)
    missing_in_bm25: list[str] = Field(default_factory=list)
    orphan_in_bm25: list[str] = Field(default_factory=list)
    version_mismatches: list[str] = Field(default_factory=list)
    pending_draft_sources: list[str] = Field(default_factory=list)
    published_version_changes: list[str] = Field(default_factory=list)
    is_drifted: bool = False


class SyncReport(BaseModel):
    action: str
    synced_sources: int = 0
    dense_status: str = "ok"
    bm25_status: str = "ok"
    overall_status: SyncStatus = SyncStatus.SYNCED
    errors: list[str] = Field(default_factory=list)
    drift_after: DriftReport | None = None


class KnowledgeIndexSynchronizer:
    """
    Outbox-based synchronization between CanonicalKnowledgeStore (SQLite)
    and derived Dense (ChromaDB `marketing_knowledge_v2`) + Sparse (BM25 JSON) indexes.
    """

    def __init__(
        self,
        *,
        store: CanonicalKnowledgeStore,
        chroma_db_path: str | Path,
        bm25_index_path: str | Path,
        collection_name: str = "marketing_knowledge_v2",
        embedding_fn: Any | None = None,
        dense_backend_override: Any | None = None,
        bm25_backend_override: BM25OkapiIndex | None = None,
    ) -> None:
        if collection_name in _PROTECTED_LEGACY_COLLECTIONS:
            raise ValueError(
                f"KnowledgeIndexSynchronizer cannot modify protected legacy collection '{collection_name}'."
            )
        self.store = store
        self.chroma_db_path = Path(chroma_db_path)
        self.bm25_index_path = Path(bm25_index_path)
        self.collection_name = collection_name
        self.embedding_fn = embedding_fn or SimpleHashEmbeddingFunction()
        self._dense_override = dense_backend_override
        self._bm25_override = bm25_backend_override

    def _get_chroma_collection(self, *, create_if_missing: bool = True) -> Any:
        if self._dense_override is not None:
            return self._dense_override
        os.makedirs(self.chroma_db_path, exist_ok=True)
        client = chromadb.PersistentClient(path=str(self.chroma_db_path))
        if create_if_missing:
            return client.get_or_create_collection(
                name=self.collection_name,
                embedding_function=self.embedding_fn,
            )
        names = {c.name for c in client.list_collections()}
        if self.collection_name not in names:
            return None
        return client.get_collection(name=self.collection_name, embedding_function=self.embedding_fn)

    def _load_or_init_bm25(self) -> BM25OkapiIndex:
        if self._bm25_override is not None:
            return self._bm25_override
        if self.bm25_index_path.exists():
            return BM25OkapiIndex.load(self.bm25_index_path)
        return BM25OkapiIndex()

    def _save_bm25(self, bm25: BM25OkapiIndex) -> None:
        if self._bm25_override is not None:
            return
        bm25.save(self.bm25_index_path)

    def sync_source(
        self,
        source_id: str,
        version: str,
        *,
        action: str = "publish",
        sync_id: str | None = None,
    ) -> IndexSyncRecord:
        if sync_id is not None:
            target_sync_id = sync_id
        else:
            existing_pending = self.store.get_pending_sync_record(
                source_id=source_id,
                version=version,
                target_action=action,
            )
            if existing_pending is not None:
                target_sync_id = existing_pending.sync_id
            else:
                pending = self.store.upsert_sync_record(
                    source_id=source_id,
                    version=version,
                    target_action=action,
                    dense_status="PENDING",
                    bm25_status="PENDING",
                    overall_status=SyncStatus.PENDING,
                )
                target_sync_id = pending.sync_id

        published_chunks = [c for c in self.store.list_published_chunks() if c["source_id"] == source_id]
        expected_ids = {c["chunk_id"] for c in published_chunks}

        dense_ok = False
        bm25_ok = False
        dense_status = "FAILED"
        bm25_status = "FAILED"
        errors: list[str] = []

        # 1. Synchronize Dense (ChromaDB)
        try:
            col = self._get_chroma_collection(create_if_missing=True)
            existing = col.get(where={"source_id": source_id})
            existing_ids = list(existing.get("ids") or [])
            stale_ids = [cid for cid in existing_ids if cid not in expected_ids]
            if stale_ids:
                col.delete(ids=stale_ids)
            if published_chunks:
                col.upsert(
                    ids=[c["chunk_id"] for c in published_chunks],
                    documents=[c["text"] for c in published_chunks],
                    metadatas=[c["metadata"] for c in published_chunks],
                )
            dense_ok = True
            dense_status = "SYNCED"
        except Exception as exc:
            err = redact_sensitive_text(str(exc))
            errors.append(f"dense: {err}")
            logger.warning("Dense sync failed for %s: %s", source_id, err)

        # 2. Synchronize BM25
        try:
            bm25 = self._load_or_init_bm25()
            stale_bm25 = [
                doc_id
                for doc_id in bm25.document_ids
                if bm25.documents.get(doc_id, {}).get("metadata", {}).get("source_id") == source_id
                and doc_id not in expected_ids
            ]
            if stale_bm25:
                bm25.remove_documents(stale_bm25)
            if published_chunks:
                bm25.add_documents(published_chunks)
            self._save_bm25(bm25)
            bm25_ok = True
            bm25_status = "SYNCED"
        except Exception as exc:
            err = redact_sensitive_text(str(exc))
            errors.append(f"bm25: {err}")
            logger.warning("BM25 sync failed for %s: %s", source_id, err)

        if dense_ok and bm25_ok:
            overall = SyncStatus.SYNCED
        elif dense_ok or bm25_ok:
            overall = SyncStatus.DRIFTED
        else:
            overall = SyncStatus.FAILED

        return self.store.upsert_sync_record(
            sync_id=target_sync_id,
            source_id=source_id,
            version=version,
            target_action=action,
            dense_status=dense_status,
            bm25_status=bm25_status,
            overall_status=overall,
            error_message="; ".join(errors) if errors else None,
        )

    def detect_drift(self) -> DriftReport:
        published = self.store.list_published_chunks()
        expected_map = {c["chunk_id"]: c for c in published}
        expected_ids = set(expected_map.keys())

        dense_ids: set[str] = set()
        dense_meta_map: dict[str, dict[str, Any]] = {}
        try:
            col = self._get_chroma_collection(create_if_missing=False)
            if col is not None:
                got = col.get(include=["metadatas"])
                for cid, meta in zip(got.get("ids") or [], got.get("metadatas") or []):
                    dense_ids.add(str(cid))
                    dense_meta_map[str(cid)] = dict(meta or {})
        except Exception as exc:
            logger.warning("Drift detection dense read failed: %s", exc)

        bm25_ids: set[str] = set()
        bm25_meta_map: dict[str, dict[str, Any]] = {}
        try:
            bm25 = self._load_or_init_bm25()
            bm25_ids = set(bm25.document_ids)
            for doc_id in bm25_ids:
                bm25_meta_map[doc_id] = dict(bm25.documents.get(doc_id, {}).get("metadata") or {})
        except Exception as exc:
            logger.warning("Drift detection BM25 read failed: %s", exc)

        version_mismatches: list[str] = []
        for cid, exp in expected_map.items():
            exp_ver = str(exp["version"])
            if cid in dense_meta_map and str(dense_meta_map[cid].get("version") or "") != exp_ver:
                version_mismatches.append(f"dense:{cid}")
            if cid in bm25_meta_map and str(bm25_meta_map[cid].get("version") or "") != exp_ver:
                version_mismatches.append(f"bm25:{cid}")

        missing_dense = sorted(expected_ids - dense_ids)
        orphan_dense = sorted(dense_ids - expected_ids)
        missing_bm25 = sorted(expected_ids - bm25_ids)
        orphan_bm25 = sorted(bm25_ids - expected_ids)
        pending_drafts = self.store.list_pending_draft_sources()
        is_drifted = bool(missing_dense or orphan_dense or missing_bm25 or orphan_bm25 or version_mismatches)

        return DriftReport(
            expected_chunk_count=len(expected_ids),
            dense_chunk_count=len(dense_ids),
            bm25_chunk_count=len(bm25_ids),
            missing_in_dense=missing_dense,
            orphan_in_dense=orphan_dense,
            missing_in_bm25=missing_bm25,
            orphan_in_bm25=orphan_bm25,
            version_mismatches=sorted(version_mismatches),
            pending_draft_sources=pending_drafts,
            published_version_changes=sorted(version_mismatches),
            is_drifted=is_drifted,
        )

    def reconcile(self) -> SyncReport:
        """Idempotently repair missing, orphan, or version-mismatched chunks across both derived backends."""
        published = self.store.list_published_chunks()
        expected_ids = {c["chunk_id"] for c in published}
        errors: list[str] = []
        dense_status = "SYNCED"
        bm25_status = "SYNCED"

        try:
            col = self._get_chroma_collection(create_if_missing=True)
            existing_ids = set(col.get().get("ids") or [])
            orphans = sorted(existing_ids - expected_ids)
            if orphans:
                col.delete(ids=orphans)
            if published:
                col.upsert(
                    ids=[c["chunk_id"] for c in published],
                    documents=[c["text"] for c in published],
                    metadatas=[c["metadata"] for c in published],
                )
        except Exception as exc:
            dense_status = "FAILED"
            errors.append(f"dense: {redact_sensitive_text(str(exc))}")

        try:
            bm25 = self._load_or_init_bm25()
            bm25.build(published)
            self._save_bm25(bm25)
        except Exception as exc:
            bm25_status = "FAILED"
            errors.append(f"bm25: {redact_sensitive_text(str(exc))}")

        overall = SyncStatus.SYNCED if not errors else (SyncStatus.DRIFTED if dense_status == "SYNCED" or bm25_status == "SYNCED" else SyncStatus.FAILED)
        if overall == SyncStatus.SYNCED:
            for rec in self.store.list_sync_records():
                if rec.overall_status != SyncStatus.SYNCED:
                    self.store.upsert_sync_record(
                        sync_id=rec.sync_id,
                        source_id=rec.source_id,
                        version=rec.version,
                        target_action=rec.target_action,
                        dense_status="SYNCED",
                        bm25_status="SYNCED",
                        overall_status=SyncStatus.SYNCED,
                    )

        drift = self.detect_drift()
        return SyncReport(
            action="reconcile",
            synced_sources=len({c["source_id"] for c in published}),
            dense_status=dense_status,
            bm25_status=bm25_status,
            overall_status=overall,
            errors=errors,
            drift_after=drift,
        )

    def rebuild_all(self) -> SyncReport:
        """Rebuild derived ChromaDB `marketing_knowledge_v2` and BM25 index from canonical store."""
        published = self.store.list_published_chunks()
        errors: list[str] = []
        dense_status = "SYNCED"
        bm25_status = "SYNCED"

        try:
            if self._dense_override is not None:
                col = self._dense_override
                existing_ids = list(col.get().get("ids") or [])
                if existing_ids:
                    col.delete(ids=existing_ids)
            else:
                os.makedirs(self.chroma_db_path, exist_ok=True)
                client = chromadb.PersistentClient(path=str(self.chroma_db_path))
                if self.collection_name in {c.name for c in client.list_collections()}:
                    client.delete_collection(name=self.collection_name)
                col = client.get_or_create_collection(
                    name=self.collection_name,
                    embedding_function=self.embedding_fn,
                )
            if published:
                col.upsert(
                    ids=[c["chunk_id"] for c in published],
                    documents=[c["text"] for c in published],
                    metadatas=[c["metadata"] for c in published],
                )
        except Exception as exc:
            dense_status = "FAILED"
            errors.append(f"dense: {redact_sensitive_text(str(exc))}")

        try:
            bm25 = BM25OkapiIndex().build(published)
            self._save_bm25(bm25)
        except Exception as exc:
            bm25_status = "FAILED"
            errors.append(f"bm25: {redact_sensitive_text(str(exc))}")

        overall = SyncStatus.SYNCED if not errors else (SyncStatus.DRIFTED if dense_status == "SYNCED" or bm25_status == "SYNCED" else SyncStatus.FAILED)
        error_text = "; ".join(errors) if errors else None
        for rec in self.store.list_sync_records():
            if rec.overall_status != SyncStatus.SYNCED:
                self.store.upsert_sync_record(
                    sync_id=rec.sync_id,
                    source_id=rec.source_id,
                    version=rec.version,
                    target_action=rec.target_action,
                    dense_status=dense_status,
                    bm25_status=bm25_status,
                    overall_status=overall,
                    error_message=error_text,
                )
        drift = self.detect_drift()
        return SyncReport(
            action="rebuild_all",
            synced_sources=len({c["source_id"] for c in published}),
            dense_status=dense_status,
            bm25_status=bm25_status,
            overall_status=overall,
            errors=errors,
            drift_after=drift,
        )

    def filter_authorized_hits(self, hits: list[RetrievalHit]) -> list[RetrievalHit]:
        """
        Defense-in-depth gate: strip any hit whose published_version or chunk is not currently
        PUBLISHED & non-deleted in CanonicalKnowledgeStore, while keeping live published_version
        accessible when a newer draft version is being edited.
        """
        authorized: list[RetrievalHit] = []
        auth_cache: dict[str, tuple[Any, Any, set[str]]] = {}
        for hit in hits:
            src_id = str(hit.source_id or (hit.metadata or {}).get("source_id") or "")
            if not src_id:
                continue
            if src_id not in auth_cache:
                src = self.store.get_source(src_id)
                pub_ver = (
                    self.store.get_version(src_id, src.published_version)
                    if src is not None and src.published_version is not None
                    else None
                )
                pub_chunk_ids = (
                    {str(c["chunk_id"]) for c in pub_ver.chunks}
                    if pub_ver is not None
                    else set()
                )
                auth_cache[src_id] = (src, pub_ver, pub_chunk_ids)

            src, pub_ver, pub_chunk_ids = auth_cache[src_id]
            if src is None or src.is_deleted or not src.published_version:
                continue
            if pub_ver is None or pub_ver.lifecycle_status != LifecycleStatus.PUBLISHED.value:
                continue
            if hit.chunk_id not in pub_chunk_ids:
                continue
            hit_ver = str((hit.metadata or {}).get("version") or "")
            if hit_ver and hit_ver != src.published_version:
                continue
            authorized.append(hit)
        return authorized
