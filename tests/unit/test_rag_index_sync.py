from __future__ import annotations

import pytest

from src.rag.bm25 import BM25OkapiIndex
from src.rag.index_sync import KnowledgeIndexSynchronizer
from src.rag.lifecycle import KnowledgeLifecycleService
from src.rag.lifecycle_store import CanonicalKnowledgeStore, SyncStatus
from src.rag.schemas import RetrievalHit


def _mk_chunk(chunk_id: str, text: str) -> dict:
    return {"chunk_id": chunk_id, "text": text, "metadata": {"source": "Doc", "section_path": "S1"}}


def test_index_sync_protects_legacy_and_handles_publish_update_deprecate_and_drift(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    with pytest.raises(ValueError, match="protected legacy"):
        KnowledgeIndexSynchronizer(
            store=store,
            chroma_db_path=tmp_path / "chroma",
            bm25_index_path=tmp_path / "bm25.json",
            collection_name="brand_knowledge",
        )

    sync = KnowledgeIndexSynchronizer(
        store=store,
        chroma_db_path=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_v2.json",
        collection_name="marketing_knowledge_v2",
    )
    svc = KnowledgeLifecycleService(store, synchronizer=sync)

    svc.create_source(
        source_id="src_1",
        knowledge_id="k1",
        title="Doc 1",
        knowledge_type="BEST_PRACTICE",
        domain="content_marketing",
        category="cat",
        source_ref="doc1.txt",
        chunks=[_mk_chunk("c1_v1", "TikTok Galaxy S26 v1 playbook.")],
        actor="editor",
    )
    svc.submit_for_review("src_1", actor="editor")
    svc.verify_source("src_1", actor="reviewer", reason="ok")
    svc.publish_source("src_1", actor="publisher")

    drift = sync.detect_drift()
    assert drift.is_drifted is False
    assert drift.expected_chunk_count == 1
    assert drift.dense_chunk_count == 1
    assert drift.bm25_chunk_count == 1

    # Update & publish v1.1.0 -> old c1_v1 must be purged from both backends
    svc.update_source("src_1", chunks=[_mk_chunk("c1_v2", "TikTok Galaxy S26 v2 updated.")], actor="editor", reason="v2")
    svc.submit_for_review("src_1", actor="editor")
    svc.verify_source("src_1", actor="reviewer", reason="ok v2")
    svc.publish_source("src_1", actor="publisher")

    bm25_loaded = BM25OkapiIndex.load(tmp_path / "bm25_v2.json")
    assert bm25_loaded.document_ids == ["c1_v2"]
    assert sync.detect_drift().is_drifted is False

    # Deprecate -> chunks removed from both backends
    svc.deprecate_source("src_1", actor="admin", reason="Retired")
    assert sync.detect_drift().expected_chunk_count == 0
    assert sync.detect_drift().is_drifted is False
    assert BM25OkapiIndex.load(tmp_path / "bm25_v2.json").count() == 0


def test_index_sync_partial_failure_reconciliation_rebuild_and_auth_filter(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")

    class FailingDense:
        def get(self, **kwargs):
            return {"ids": [], "metadatas": []}

        def upsert(self, **kwargs):
            raise RuntimeError("ChromaDB write timeout")

        def delete(self, **kwargs):
            raise RuntimeError("ChromaDB delete timeout")

    failing_sync = KnowledgeIndexSynchronizer(
        store=store,
        chroma_db_path=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_v2.json",
        dense_backend_override=FailingDense(),
    )
    svc = KnowledgeLifecycleService(store, synchronizer=failing_sync)
    svc.create_source(
        source_id="src_fail",
        knowledge_id="k_fail",
        title="Fail Doc",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="fail.txt",
        chunks=[_mk_chunk("c_fail", "Resilient brand positioning concept.")],
        actor="editor",
    )
    svc.submit_for_review("src_fail", actor="editor")
    svc.verify_source("src_fail", actor="reviewer", reason="ok")
    svc.publish_source("src_fail", actor="publisher")

    records = store.list_sync_records(status=SyncStatus.DRIFTED)
    assert len(records) == 1
    assert records[0].dense_status == "FAILED"
    assert records[0].bm25_status == "SYNCED"

    # Reconcile with real ChromaDB backend recovers cleanly
    real_sync = KnowledgeIndexSynchronizer(
        store=store,
        chroma_db_path=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_v2.json",
    )
    rec_report = real_sync.reconcile()
    assert rec_report.overall_status == SyncStatus.SYNCED
    assert rec_report.drift_after.is_drifted is False

    # filter_authorized_hits blocks hits from deprecated/unpublished sources even if an index lags
    stale_hit = RetrievalHit(
        document_id="c_fail",
        source_id="src_fail",
        chunk_id="c_fail",
        content="Stale",
        metadata={"source_id": "src_fail", "version": "1.0.0"},
        retrieval_method="hybrid",
    )
    assert len(real_sync.filter_authorized_hits([stale_hit])) == 1
    # Deprecate in canonical store via a separate service without sync to simulate index lag
    lag_svc = KnowledgeLifecycleService(store, synchronizer=None)
    lag_svc.deprecate_source("src_fail", actor="admin", reason="Lagged index test")
    assert real_sync.filter_authorized_hits([stale_hit]) == []
    assert real_sync.detect_drift().is_drifted is True

    rebuild_report = real_sync.rebuild_all()
    assert rebuild_report.overall_status == SyncStatus.SYNCED
    assert rebuild_report.drift_after.is_drifted is False


def test_def01_draft_update_keeps_v1_authorized_and_no_false_drift(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    sync = KnowledgeIndexSynchronizer(
        store=store,
        chroma_db_path=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_v2.json",
    )
    svc = KnowledgeLifecycleService(store, synchronizer=sync)

    svc.create_source(
        source_id="s1",
        knowledge_id="k1",
        title="Doc 1",
        knowledge_type="BEST_PRACTICE",
        domain="content_marketing",
        category="cat",
        source_ref="doc1.txt",
        chunks=[_mk_chunk("c1_v1", "Published v1.0.0")],
        actor="editor",
    )
    svc.submit_for_review("s1", actor="editor")
    svc.verify_source("s1", actor="reviewer", reason="ok")
    svc.publish_source("s1", actor="publisher")

    hit_v1 = RetrievalHit(
        document_id="c1_v1",
        source_id="s1",
        chunk_id="c1_v1",
        content="Published v1.0.0",
        metadata={"source_id": "s1", "version": "1.0.0"},
        retrieval_method="hybrid",
    )
    hit_v2_draft = RetrievalHit(
        document_id="c1_v2",
        source_id="s1",
        chunk_id="c1_v2",
        content="Draft v1.1.0",
        metadata={"source_id": "s1", "version": "1.1.0"},
        retrieval_method="hybrid",
    )

    # Create draft v1.1.0 -> v1.0.0 remains authorized, v1.1.0 is blocked, no false drift
    svc.update_source("s1", chunks=[_mk_chunk("c1_v2", "Draft v1.1.0")], actor="editor", reason="draft")
    drift = sync.detect_drift()
    assert drift.is_drifted is False
    assert drift.pending_draft_sources == ["s1"]
    assert [h.chunk_id for h in sync.filter_authorized_hits([hit_v1, hit_v2_draft])] == ["c1_v1"]

    # Publish v1.1.0 -> v1.1.0 becomes authorized, v1.0.0 is blocked
    svc.submit_for_review("s1", actor="editor")
    svc.verify_source("s1", actor="reviewer", reason="ok v2")
    svc.publish_source("s1", actor="publisher")
    assert sync.detect_drift().pending_draft_sources == []
    assert [h.chunk_id for h in sync.filter_authorized_hits([hit_v1, hit_v2_draft])] == ["c1_v2"]


def test_aud2_03_rebuild_all_outbox_state_semantics_and_failures(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    # Simulate crash after SQLite commit (synchronizer=None leaves PENDING outbox records)
    svc_nosync = KnowledgeLifecycleService(store, synchronizer=None)
    for sid, txt in (("s_a", "Alpha marketing guide"), ("s_b", "Beta marketing guide"), ("s_del", "Deleted guide")):
        svc_nosync.create_source(
            source_id=sid,
            knowledge_id=f"k.{sid}",
            title=sid,
            knowledge_type="CONCEPT",
            domain="brand_management",
            category="cat",
            source_ref=f"{sid}.txt",
            chunks=[_mk_chunk(f"c_{sid}", txt)],
            actor="ed",
        )
        svc_nosync.submit_for_review(sid, actor="ed")
        svc_nosync.verify_source(sid, actor="rev", reason="ok")
        svc_nosync.publish_source(sid, actor="pub")
    svc_nosync.soft_delete_source("s_del", actor="adm", reason="removed")

    pending_before = store.list_sync_records()
    assert len(pending_before) == 4
    assert all(r.overall_status == SyncStatus.PENDING for r in pending_before)

    # 1. Partial failure: Dense fails, BM25 succeeds -> outbox becomes DRIFTED (NOT SYNCED)
    class FailingDense:
        def get(self, **kwargs):
            return {"ids": [], "metadatas": []}
        def upsert(self, **kwargs):
            raise RuntimeError("Dense write down")
        def delete(self, **kwargs):
            pass

    partial_sync = KnowledgeIndexSynchronizer(
        store=store,
        chroma_db_path=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_v2.json",
        dense_backend_override=FailingDense(),
    )
    rep_dense_fail = partial_sync.rebuild_all()
    assert rep_dense_fail.overall_status == SyncStatus.DRIFTED
    assert rep_dense_fail.dense_status == "FAILED"
    assert rep_dense_fail.bm25_status == "SYNCED"
    recs_after_fail = store.list_sync_records()
    assert len(recs_after_fail) == 4  # zero duplicate outbox rows
    assert all(r.overall_status == SyncStatus.DRIFTED and r.dense_status == "FAILED" and r.bm25_status == "SYNCED" for r in recs_after_fail)

    # 2. Partial failure: BM25 fails, Dense succeeds -> outbox reflects bm25=FAILED, dense=SYNCED
    real_sync = KnowledgeIndexSynchronizer(
        store=store,
        chroma_db_path=tmp_path / "chroma",
        bm25_index_path=tmp_path / "bm25_v2.json",
    )
    orig_save = real_sync._save_bm25
    real_sync._save_bm25 = lambda _b: (_ for _ in ()).throw(OSError("BM25 disk full"))
    rep_bm25_fail = real_sync.rebuild_all()
    assert rep_bm25_fail.overall_status == SyncStatus.DRIFTED
    assert rep_bm25_fail.dense_status == "SYNCED"
    assert rep_bm25_fail.bm25_status == "FAILED"

    # 3. Full recovery rebuild -> all PENDING/DRIFTED records transition to SYNCED, idempotent on retry
    real_sync._save_bm25 = orig_save
    rep_ok = real_sync.rebuild_all()
    assert rep_ok.overall_status == SyncStatus.SYNCED
    assert rep_ok.drift_after.is_drifted is False
    assert rep_ok.drift_after.expected_chunk_count == 2  # s_del excluded
    recs_ok = store.list_sync_records()
    assert len(recs_ok) == 4
    assert all(r.overall_status == SyncStatus.SYNCED and r.error_message is None for r in recs_ok)

    # Idempotent retry
    rep_retry = real_sync.rebuild_all()
    assert rep_retry.overall_status == SyncStatus.SYNCED
    assert len(store.list_sync_records()) == 4
