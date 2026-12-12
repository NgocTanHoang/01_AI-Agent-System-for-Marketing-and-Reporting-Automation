from __future__ import annotations

import pytest

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    ReliabilityLevel,
)
from src.rag.lifecycle import (
    DuplicateContentError,
    InvalidLifecycleTransitionError,
    KnowledgeLifecycleService,
    LifecyclePolicyError,
)
from src.rag.lifecycle_store import CanonicalKnowledgeStore, LifecycleStatus


def _chunk(chunk_id: str, text: str) -> dict:
    return {
        "chunk_id": chunk_id,
        "text": text,
        "metadata": {"source": "Playbook", "section_path": "Sec 1"},
    }


def test_lifecycle_create_verify_publish_update_restore_and_audit(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    svc = KnowledgeLifecycleService(store)

    src = svc.create_source(
        source_id="src_playbook",
        knowledge_id="bp.tiktok",
        title="TikTok Playbook",
        knowledge_type="BEST_PRACTICE",
        domain="content_marketing",
        category="playbook",
        source_ref="didongviet_brand_playbook.txt",
        chunks=[_chunk("c_v1", "TikTok v1: focus on AI camera.")],
        actor="editor_1",
    )
    assert src.lifecycle_status == LifecycleStatus.DRAFT
    assert src.active_version == "1.0.0"

    # Invalid direct jump DRAFT -> PUBLISHED must fail
    with pytest.raises(InvalidLifecycleTransitionError):
        svc.publish_source("src_playbook", actor="admin_1")

    svc.submit_for_review("src_playbook", actor="editor_1")
    svc.verify_source("src_playbook", actor="reviewer_1", reason="Verified against brand doc")
    pub = svc.publish_source("src_playbook", actor="publisher_1")
    assert pub.lifecycle_status == LifecycleStatus.PUBLISHED
    assert pub.published_version == "1.0.0"

    # Update creates immutable 1.1.0 without overwriting 1.0.0
    upd = svc.update_source(
        "src_playbook",
        chunks=[_chunk("c_v2", "TikTok v2: focus on Galaxy S26 trade-in.")],
        actor="editor_2",
        reason="Updated for S26 launch",
    )
    assert upd.active_version == "1.1.0"
    assert upd.published_version == "1.0.0"
    assert len(svc.list_versions("src_playbook")) == 2
    assert store.get_version("src_playbook", "1.0.0") is not None

    # Restore previous version 1.0.0 into 1.2.0
    restored_ver = svc.restore_version("src_playbook", target_version="1.0.0", actor="editor_2", reason="Rollback content")
    assert restored_ver.active_version == "1.2.0"
    assert "AI camera" in store.get_version("src_playbook", "1.2.0").chunks[0]["text"]

    # Audit log redacts accidental secrets
    svc.submit_for_review("src_playbook", actor="editor_2", reason="Using key nvapi-secretkey123456")
    logs = svc.get_audit_logs("src_playbook")
    assert len(logs) >= 5
    assert all("nvapi-secretkey123456" not in log.reason for log in logs)
    assert any("[REDACTED]" in log.reason for log in logs)


def test_lifecycle_llm_quarantine_soft_delete_and_deprecate(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    svc = KnowledgeLifecycleService(store)

    llm_src = svc.create_source(
        source_id="src_llm",
        knowledge_id="llm.draft",
        title="LLM Draft",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="draft",
        source_ref="llm_output",
        chunks=[_chunk("c_llm", "Unverified LLM claim.")],
        actor="system",
        source_tier=KnowledgeSourceTier.LLM_GENERATED.value,
        origin_category=KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value,
        reliability_level=ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value,
    )
    assert llm_src.lifecycle_status == LifecycleStatus.QUARANTINED

    with pytest.raises(InvalidLifecycleTransitionError):
        svc.verify_source("src_llm", actor="admin", reason="Attempt verify")
    with pytest.raises(InvalidLifecycleTransitionError):
        svc.publish_source("src_llm", actor="admin")

    # Missing provenance blocked from verify
    bad_src = svc.create_source(
        source_id="src_bad_prov",
        knowledge_id="k.bad",
        title=" ",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="doc.txt",
        chunks=[_chunk("c_bp", "Text")],
        actor="editor",
    )
    svc.submit_for_review("src_bad_prov", actor="editor")
    with pytest.raises(LifecyclePolicyError, match="incomplete provenance"):
        svc.verify_source("src_bad_prov", actor="reviewer", reason="check")

    # Soft delete & restore preserve version history
    svc.create_source(
        source_id="src_del",
        knowledge_id="k.del",
        title="Deletable",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="doc.txt",
        chunks=[_chunk("c_del", "Content")],
        actor="editor",
    )
    svc.submit_for_review("src_del", actor="editor")
    svc.verify_source("src_del", actor="reviewer", reason="ok")
    svc.publish_source("src_del", actor="publisher")

    deleted = svc.soft_delete_source("src_del", actor="admin", reason="Outdated")
    assert deleted.is_deleted is True
    assert deleted.lifecycle_status == LifecycleStatus.ARCHIVED
    assert deleted.published_version is None
    assert store.get_version("src_del", "1.0.0") is not None

    restored = svc.restore_source("src_del", actor="admin")
    assert restored.is_deleted is False
    assert restored.lifecycle_status == LifecycleStatus.DRAFT


def test_def01_draft_update_preserves_published_version_and_failed_publish(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    svc = KnowledgeLifecycleService(store)

    svc.create_source(
        source_id="src_ver",
        knowledge_id="k.ver",
        title="Versioned Doc",
        knowledge_type="BEST_PRACTICE",
        domain="content_marketing",
        category="playbook",
        source_ref="doc.txt",
        chunks=[_chunk("c_v1", "Published v1.0.0 content.")],
        actor="editor",
    )
    svc.submit_for_review("src_ver", actor="editor")
    svc.verify_source("src_ver", actor="reviewer", reason="ok")
    svc.publish_source("src_ver", actor="publisher")

    # Create draft v1.1.0 -> v1.0.0 MUST stay PUBLISHED in list_published_chunks and chunk_lookup
    upd = svc.update_source(
        "src_ver",
        chunks=[_chunk("c_v2", "Draft v1.1.0 content.")],
        actor="editor",
        reason="New draft",
    )
    assert upd.active_version == "1.1.0"
    assert upd.published_version == "1.0.0"
    assert upd.lifecycle_status == LifecycleStatus.DRAFT
    assert store.get_version("src_ver", "1.0.0").lifecycle_status == LifecycleStatus.PUBLISHED.value
    assert store.get_version("src_ver", "1.1.0").lifecycle_status == LifecycleStatus.DRAFT.value

    pub_chunks = store.list_published_chunks()
    assert [c["chunk_id"] for c in pub_chunks] == ["c_v1"]
    lookup = store.build_chunk_lookup(include_historical=True)
    assert lookup["c_v1"]["lifecycle_status"] == "PUBLISHED"
    assert lookup["c_v1"]["verification_status"] == "verified"
    assert lookup["c_v2"]["lifecycle_status"] == "DRAFT"
    assert lookup["c_v2"]["verification_status"] == "unverified"

    # Attempted invalid publish while still DRAFT fails and leaves v1.0.0 intact
    with pytest.raises(InvalidLifecycleTransitionError):
        svc.publish_source("src_ver", actor="publisher")
    assert [c["chunk_id"] for c in store.list_published_chunks()] == ["c_v1"]

    # Valid publish of v1.1.0 supersedes v1.0.0
    svc.submit_for_review("src_ver", actor="editor")
    svc.verify_source("src_ver", actor="reviewer", reason="verified v2")
    pub2 = svc.publish_source("src_ver", actor="publisher")
    assert pub2.published_version == "1.1.0"
    assert store.get_version("src_ver", "1.0.0").lifecycle_status == LifecycleStatus.DEPRECATED.value
    assert store.get_version("src_ver", "1.1.0").lifecycle_status == LifecycleStatus.PUBLISHED.value
    assert [c["chunk_id"] for c in store.list_published_chunks()] == ["c_v2"]


def test_def03_atomic_lifecycle_and_outbox_rollback_and_retry(tmp_path, monkeypatch):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    svc = KnowledgeLifecycleService(store)

    svc.create_source(
        source_id="src_tx",
        knowledge_id="k.tx",
        title="Tx Doc",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="tx.txt",
        chunks=[_chunk("c_tx", "Atomic outbox concept.")],
        actor="editor",
    )
    svc.submit_for_review("src_tx", actor="editor")
    svc.verify_source("src_tx", actor="reviewer", reason="ok")
    logs_before = len(svc.get_audit_logs("src_tx"))

    # 1. Inject failure before outbox write
    orig_write = svc._write_outbox_in_tx

    def fail_before_outbox(*args, **kwargs):
        raise RuntimeError("Simulated crash before outbox")

    monkeypatch.setattr(svc, "_write_outbox_in_tx", fail_before_outbox)
    with pytest.raises(RuntimeError, match="before outbox"):
        svc.publish_source("src_tx", actor="publisher", idempotency_key="pub-key-1")
    assert svc.get_source("src_tx").lifecycle_status == LifecycleStatus.VERIFIED
    assert svc.get_source("src_tx").published_version is None
    assert len(svc.get_audit_logs("src_tx")) == logs_before
    assert store.list_sync_records() == []

    # 2. Inject failure during outbox write (after partial or inside upsert)
    def fail_during_outbox(conn, **kwargs):
        orig_write(conn, **kwargs)
        raise RuntimeError("Simulated crash during outbox")

    monkeypatch.setattr(svc, "_write_outbox_in_tx", fail_during_outbox)
    with pytest.raises(RuntimeError, match="during outbox"):
        svc.publish_source("src_tx", actor="publisher", idempotency_key="pub-key-1")
    assert svc.get_source("src_tx").lifecycle_status == LifecycleStatus.VERIFIED
    assert store.list_sync_records() == []

    # 3. Restore and succeed; idempotent outbox key prevents duplicate event on retry
    monkeypatch.setattr(svc, "_write_outbox_in_tx", orig_write)
    pub = svc.publish_source("src_tx", actor="publisher", idempotency_key="pub-key-1")
    assert pub.lifecycle_status == LifecycleStatus.PUBLISHED
    records = store.list_sync_records()
    assert len(records) == 1
    assert records[0].overall_status.value == "PENDING"
    # Calling _write_outbox_in_tx again with same idempotency_key returns existing single logical event
    with store.transaction() as conn:
        dup = svc._write_outbox_in_tx(
            conn,
            source_id="src_tx",
            version="1.0.0",
            action="publish",
            idempotency_key="pub-key-1",
        )
    assert dup.sync_id == records[0].sync_id
    assert len(store.list_sync_records()) == 1


def test_def02_secret_redaction_across_all_audit_and_sync_paths(tmp_path):
    import sqlite3

    db_path = tmp_path / "lifecycle.db"
    store = CanonicalKnowledgeStore(db_path)
    svc = KnowledgeLifecycleService(store)

    svc.create_source(
        source_id="src_sec",
        knowledge_id="k.sec",
        title="Security Doc",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="sec.txt",
        chunks=[_chunk("c_sec", "Safe content.")],
        actor="editor_user",
        reason="Initial setup without secrets",
    )

    synthetic_samples = [
        ("Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9_fake", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9_fake"),
        ("Authorization: Basic dXNlcjpzdXBlcnNlY3JldA==", "dXNlcjpzdXBlcnNlY3JldA=="),
        ("updated with password=FakePass12345 for check", "FakePass12345"),
        ('reason middle passwd: "FakePassQuoted99" trailing text', "FakePassQuoted99"),
        ("api_key=sk-proj-9999888877776666fake", "sk-proj-9999888877776666fake"),
        ("apikey: sk-or-v1-fakeopenrouterkey12345", "sk-or-v1-fakeopenrouterkey12345"),
        ("header secret='FakeClientSecret777' verified", "FakeClientSecret777"),
        ("access_token=fake_access_tok_12345 refresh_token=fake_refresh_tok_67890", "fake_access_tok_12345"),
        ("using nvapi-FakeNvidiaKey123456 and gsk_FakeGroqKey123456", "gsk_FakeGroqKey123456"),
    ]

    for idx, (sample_reason, raw_secret) in enumerate(synthetic_samples, start=1):
        store.append_audit_log(
            actor=f"actor_{idx}",
            action="audit_probe",
            source_id="src_sec",
            version="1.0.0",
            previous_status="DRAFT",
            new_status="DRAFT",
            reason=sample_reason,
        )
        store.upsert_sync_record(
            source_id="src_sec",
            version="1.0.0",
            target_action="publish",
            dense_status="FAILED",
            bm25_status="SYNCED",
            overall_status="DRIFTED",
            error_message=sample_reason,
        )

    # Verify directly in raw SQLite rows that zero raw secrets exist and prose is preserved
    conn = sqlite3.connect(str(db_path))
    reasons = [r[0] for r in conn.execute("SELECT reason FROM knowledge_audit_logs").fetchall()]
    errors = [r[0] for r in conn.execute("SELECT error_message FROM index_sync_records").fetchall()]
    conn.close()

    for _, raw_secret in synthetic_samples:
        assert all(raw_secret not in r for r in reasons), f"Secret leaked in audit reason: {raw_secret}"
        assert all(raw_secret not in (e or "") for e in errors), f"Secret leaked in sync error: {raw_secret}"
    assert any("updated with password=[REDACTED] for check" == r for r in reasons)
    assert any("trailing text" in r for r in reasons)


def test_def04_sqlite_foreign_key_enforcement_and_no_cascade_delete(tmp_path):
    import sqlite3

    db_path = tmp_path / "lifecycle.db"
    store = CanonicalKnowledgeStore(db_path)
    assert store.check_foreign_keys_enabled() is True

    with store._connect() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO knowledge_versions
                (source_id, version, content_hash, lifecycle_status, chunks_json, created_at, created_by, reason)
                VALUES ('missing_src', '1.0.0', 'abc', 'DRAFT', '[]', '2026-12-03', 'ed', 'test')
                """
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO knowledge_audit_logs
                (operation_id, actor, action, source_id, version, previous_status, new_status, timestamp, reason)
                VALUES ('op_1', 'ed', 'test', 'missing_src', '1.0.0', NULL, 'DRAFT', '2026-12-03', 'test')
                """
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO index_sync_records
                (sync_id, source_id, version, target_action, dense_status, bm25_status, overall_status, updated_at)
                VALUES ('sync_1', 'missing_src', '1.0.0', 'publish', 'PENDING', 'PENDING', 'PENDING', '2026-12-03')
                """
            )

    svc = KnowledgeLifecycleService(store)
    svc.create_source(
        source_id="src_fk",
        knowledge_id="k.fk",
        title="FK Doc",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="fk.txt",
        chunks=[_chunk("c_fk", "FK content.")],
        actor="editor",
    )
    assert store.check_orphan_records() == {
        "knowledge_versions": 0,
        "knowledge_audit_logs": 0,
        "index_sync_records": 0,
    }
    # Deleting parent with existing child rows must fail (no ON DELETE CASCADE)
    with store._connect() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM knowledge_sources WHERE source_id = 'src_fk'")


def test_def07_llm_quarantine_invariant_blocks_all_bypass_paths_and_supports_derivative_lineage(tmp_path):
    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    svc = KnowledgeLifecycleService(store)

    svc.create_source(
        source_id="src_q",
        knowledge_id="k.q",
        title="LLM Claim",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="llm_gen",
        chunks=[_chunk("c_q1", "Unverified LLM generated claim.")],
        actor="llm_worker",
        source_tier=KnowledgeSourceTier.LLM_GENERATED.value,
        origin_category=KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value,
        reliability_level=ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value,
    )

    # 1. Quarantine -> archive -> restore MUST stay QUARANTINED (never DRAFT)
    svc.archive_source("src_q", actor="admin", reason="Archiving quarantined")
    restored = svc.restore_source("src_q", actor="admin", reason="Restoring archived LLM source")
    assert restored.lifecycle_status == LifecycleStatus.QUARANTINED

    # 2. Cannot submit_for_review, verify, or publish
    with pytest.raises(InvalidLifecycleTransitionError):
        svc.submit_for_review("src_q", actor="editor")
    with pytest.raises(InvalidLifecycleTransitionError):
        svc.verify_source("src_q", actor="reviewer", reason="try")
    with pytest.raises(InvalidLifecycleTransitionError):
        svc.publish_source("src_q", actor="publisher")

    # 3. update_source and restore_version keep QUARANTINED
    upd = svc.update_source("src_q", chunks=[_chunk("c_q2", "Edited LLM text.")], actor="editor", reason="edit")
    assert upd.lifecycle_status == LifecycleStatus.QUARANTINED
    rv = svc.restore_version("src_q", target_version="1.0.0", actor="editor", reason="rollback")
    assert rv.lifecycle_status == LifecycleStatus.QUARANTINED
    assert store.list_published_chunks() == []

    # 4. soft_delete -> restore_source keeps QUARANTINED
    svc.soft_delete_source("src_q", actor="admin", reason="soft delete")
    restored_sd = svc.restore_source("src_q", actor="admin", reason="restore")
    assert restored_sd.lifecycle_status == LifecycleStatus.QUARANTINED

    # 5. Human-verified derivative requires non-LLM provenance and preserves original provenance immutably
    with pytest.raises(LifecyclePolicyError):
        svc.create_human_verified_derivative(
            "src_q",
            new_source_id="src_q_bad",
            chunks=[_chunk("c_qb", "Still LLM")],
            actor="reviewer",
            reason="bad",
            evidence_ref="doc://ref",
            source_tier=KnowledgeSourceTier.LLM_GENERATED.value,
            origin_category=KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value,
            reliability_level=ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value,
        )

    deriv = svc.create_human_verified_derivative(
        "src_q",
        new_source_id="src_q_verified",
        chunks=[_chunk("c_qv", "Human-verified marketing insight backed by brand report.")],
        actor="senior_reviewer",
        reason="Verified against official Q1 report",
        evidence_ref="report://didongviet_q1_2026.pdf",
        source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
        origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE.value,
        reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
    )
    assert deriv.lifecycle_status == LifecycleStatus.PENDING_REVIEW  # NOT auto-published
    assert deriv.derived_from_source_id == "src_q"
    assert deriv.derived_from_version == "1.2.0"
    assert deriv.human_review_evidence_ref == "report://didongviet_q1_2026.pdf"

    # Original remains immutable in QUARANTINED
    orig_after = svc.get_source("src_q")
    assert orig_after.lifecycle_status == LifecycleStatus.QUARANTINED
    assert orig_after.source_tier == KnowledgeSourceTier.LLM_GENERATED.value
    assert store.list_published_chunks() == []

    # Explicit verify + publish on derivative works with full audit trail
    svc.verify_source("src_q_verified", actor="reviewer_2", reason="Confirmed")
    pub_deriv = svc.publish_source("src_q_verified", actor="publisher_1")
    assert pub_deriv.lifecycle_status == LifecycleStatus.PUBLISHED
    assert [c["chunk_id"] for c in store.list_published_chunks()] == ["c_qv"]


def test_def09_duplicate_policy_idempotency_metadata_revision_and_concurrency(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    svc = KnowledgeLifecycleService(store)

    # 1. Duplicate chunk_id and duplicate chunk hash within same version rejected by default
    with pytest.raises(ValueError, match="Duplicate chunk_id"):
        svc.create_source(
            source_id="s_dup_id",
            knowledge_id="k.d1",
            title="Dup ID",
            knowledge_type="CONCEPT",
            domain="brand_management",
            category="cat",
            source_ref="d.txt",
            chunks=[_chunk("c1", "Text A"), _chunk("c1", "Text B")],
            actor="editor",
        )
    with pytest.raises(DuplicateContentError):
        svc.create_source(
            source_id="s_dup_hash",
            knowledge_id="k.d2",
            title="Dup Hash",
            knowledge_type="CONCEPT",
            domain="brand_management",
            category="cat",
            source_ref="d.txt",
            chunks=[_chunk("c1", "Identical text"), _chunk("c2", "Identical text")],
            actor="editor",
        )

    # Allowed when explicitly requested
    svc.create_source(
        source_id="s_dup_ok",
        knowledge_id="k.d3",
        title="Dup OK",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="d.txt",
        chunks=[_chunk("c1", "Base text v1")],
        actor="editor",
    )

    # 2. Across-version duplicate content rejected unless metadata_revision=True or allow_duplicate_content=True
    with pytest.raises(DuplicateContentError):
        svc.update_source("s_dup_ok", chunks=[_chunk("c1", "Base text v1")], actor="editor", reason="accidental dup")

    meta_rev = svc.update_source(
        "s_dup_ok",
        chunks=[_chunk("c1", "Base text v1")],
        actor="editor",
        reason="Metadata-only update",
        metadata_revision=True,
        idempotency_key="upd-meta-1",
    )
    assert meta_rev.active_version == "1.1.0"

    # 3. Retry with same idempotency_key returns deterministically without creating 1.2.0
    retry_rev = svc.update_source(
        "s_dup_ok",
        chunks=[_chunk("c1", "Base text v1")],
        actor="editor",
        reason="Metadata-only update",
        metadata_revision=True,
        idempotency_key="upd-meta-1",
    )
    assert retry_rev.active_version == "1.1.0"
    assert len(svc.list_versions("s_dup_ok")) == 2

    # 4. Concurrent updates serialize via BEGIN IMMEDIATE without lost updates
    def _worker(idx: int) -> str:
        res = svc.update_source(
            "s_dup_ok",
            chunks=[_chunk(f"c_conc_{idx}", f"Concurrent unique text {idx}")],
            actor=f"worker_{idx}",
            reason=f"Concurrent update {idx}",
        )
        return res.active_version

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker, 1)
        f2 = pool.submit(_worker, 2)
        versions = sorted([f1.result(), f2.result()])
    assert versions == ["1.2.0", "1.3.0"]
    assert len(svc.list_versions("s_dup_ok")) == 4


def test_aud2_01_json_nested_malformed_url_and_sqlite_persistence_redaction(tmp_path):
    import json
    import sqlite3

    db_path = tmp_path / "lifecycle.db"
    store = CanonicalKnowledgeStore(db_path)
    svc = KnowledgeLifecycleService(store)

    svc.create_source(
        source_id="src_aud2_01",
        knowledge_id="k.aud2_01",
        title="Redaction V2",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="r.txt",
        chunks=[_chunk("c_r1", "Safe text")],
        actor="editor",
        reason='{"password":"secret-value-1","api_key":"sk-example12345"}',
    )

    samples = [
        ('{"password":"secret-value-2"}', "secret-value-2"),
        ('{"api_key":"sk-example99999"}', "sk-example99999"),
        ('{"nested":{"access_token":"token-value-nested-123"}}', "token-value-nested-123"),
        ('{"outer": {"INNER_SECRET": "MixedCaseSecret99", "note": "keep this prose"}}', "MixedCaseSecret99"),
        ("{'password': 'py-dict-secret-456', 'meta': 'safe'}", "py-dict-secret-456"),
        ('{"malformed": true, "password": "malformed-secret-789"', "malformed-secret-789"),
        ('{\n  "secret": "multiline-secret-abc",\n  "ok": "normal text"\n}', "multiline-secret-abc"),
        ("Authorization: Basic dXNlcjpzdXBlcnNlY3JldDI=", "dXNlcjpzdXBlcnNlY3JldDI="),
        ("https://example.com/cb?api_key=sk-proj-fakeurl12345&token=tok_url_987654&keep=1", "tok_url_987654"),
        ("Normal audit note without any credentials or tokens.", "Normal audit note"),
    ]

    for idx, (reason_text, _marker) in enumerate(samples, start=1):
        store.append_audit_log(
            actor=f"actor_{idx}",
            action="aud2_01_probe",
            source_id="src_aud2_01",
            version="1.0.0",
            previous_status="DRAFT",
            new_status="DRAFT",
            reason=reason_text,
        )
        store.upsert_sync_record(
            source_id="src_aud2_01",
            version="1.0.0",
            target_action="publish",
            dense_status="FAILED",
            bm25_status="SYNCED",
            overall_status="DRIFTED",
            error_message=reason_text,
        )

    conn = sqlite3.connect(str(db_path))
    audit_reasons = [r[0] for r in conn.execute("SELECT reason FROM knowledge_audit_logs").fetchall()]
    ver_reasons = [r[0] for r in conn.execute("SELECT reason FROM knowledge_versions").fetchall()]
    sync_errors = [r[0] for r in conn.execute("SELECT error_message FROM index_sync_records").fetchall()]
    conn.close()

    forbidden = [
        "secret-value-1",
        "sk-example12345",
        "secret-value-2",
        "sk-example99999",
        "token-value-nested-123",
        "MixedCaseSecret99",
        "py-dict-secret-456",
        "malformed-secret-789",
        "multiline-secret-abc",
        "dXNlcjpzdXBlcnNlY3JldDI=",
        "sk-proj-fakeurl12345",
        "tok_url_987654",
    ]
    for sec in forbidden:
        assert all(sec not in r for r in audit_reasons), f"Leaked in audit_logs: {sec}"
        assert all(sec not in r for r in ver_reasons), f"Leaked in versions: {sec}"
        assert all(sec not in (e or "") for e in sync_errors), f"Leaked in sync_records: {sec}"

    # Non-sensitive content & URL non-secret params preserved
    assert any("keep this prose" in r for r in audit_reasons)
    assert any("keep=1" in r for r in audit_reasons)
    assert any(r == "Normal audit note without any credentials or tokens." for r in audit_reasons)
    parsed_nested = json.loads(next(r for r in audit_reasons if "keep this prose" in r))
    assert parsed_nested["outer"]["INNER_SECRET"] == "[REDACTED]"


def _create_legacy_db_schema(db_path, *, include_idempotency: bool = False, with_orphan: bool = False, partial: bool = False) -> None:
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    audit_fk = ", FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)" if partial else ""
    idem_col = ", idempotency_key TEXT" if include_idempotency else ""
    conn.executescript(
        f"""
        CREATE TABLE knowledge_sources (
            source_id TEXT PRIMARY KEY, knowledge_id TEXT NOT NULL, title TEXT NOT NULL,
            knowledge_type TEXT NOT NULL, domain TEXT NOT NULL, category TEXT NOT NULL,
            source_ref TEXT NOT NULL, source_uri TEXT, source_tier TEXT NOT NULL,
            origin_category TEXT NOT NULL, reliability_level TEXT NOT NULL,
            active_version TEXT NOT NULL, published_version TEXT, lifecycle_status TEXT NOT NULL,
            is_deleted INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE knowledge_versions (
            source_id TEXT NOT NULL, version TEXT NOT NULL, content_hash TEXT NOT NULL,
            lifecycle_status TEXT NOT NULL, chunks_json TEXT NOT NULL, created_at TEXT NOT NULL,
            created_by TEXT NOT NULL, reason TEXT NOT NULL,
            PRIMARY KEY (source_id, version), FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)
        );
        CREATE TABLE knowledge_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, operation_id TEXT NOT NULL, actor TEXT NOT NULL,
            action TEXT NOT NULL, source_id TEXT NOT NULL, version TEXT NOT NULL,
            previous_status TEXT, new_status TEXT NOT NULL, timestamp TEXT NOT NULL, reason TEXT NOT NULL
            {audit_fk}
        );
        CREATE TABLE index_sync_records (
            sync_id TEXT PRIMARY KEY, source_id TEXT NOT NULL, version TEXT NOT NULL,
            target_action TEXT NOT NULL, dense_status TEXT NOT NULL, bm25_status TEXT NOT NULL,
            overall_status TEXT NOT NULL, error_message TEXT, updated_at TEXT NOT NULL
        );
        """
    )
    if include_idempotency and not partial:
        conn.execute("ALTER TABLE index_sync_records ADD COLUMN idempotency_key TEXT")
    if partial:
        # Simulate interrupted partial migration with leftover temp table
        conn.execute(
            """
            CREATE TABLE index_sync_records_fk_new (
                sync_id TEXT PRIMARY KEY, source_id TEXT NOT NULL, version TEXT NOT NULL,
                target_action TEXT NOT NULL, dense_status TEXT NOT NULL, bm25_status TEXT NOT NULL,
                overall_status TEXT NOT NULL, error_message TEXT, idempotency_key TEXT, updated_at TEXT NOT NULL
            )
            """
        )
    conn.execute(
        "INSERT INTO knowledge_sources VALUES ('s_leg','k_leg','Legacy','CONCEPT','brand_management','cat','ref',NULL,"
        "'INTERNAL_PROJECT_DATA','INTERNAL_SYNTHETIC_DATASET','INTERNAL_OPERATIONAL','1.0.0','1.0.0','PUBLISHED',0,'2026-01-01','2026-01-01')"
    )
    conn.execute("INSERT INTO knowledge_versions VALUES ('s_leg','1.0.0','h_leg','PUBLISHED','[]','2026-01-01','ed','init')")
    conn.execute(
        "INSERT INTO knowledge_audit_logs (operation_id,actor,action,source_id,version,previous_status,new_status,timestamp,reason) "
        "VALUES ('op_leg','ed','publish','s_leg','1.0.0','VERIFIED','PUBLISHED','2026-01-01T00:00:00','Legacy publish')"
    )
    if include_idempotency and not partial:
        conn.execute(
            "INSERT INTO index_sync_records (sync_id,source_id,version,target_action,dense_status,bm25_status,overall_status,error_message,updated_at,idempotency_key) "
            "VALUES ('sync_leg','s_leg','1.0.0','publish','SYNCED','SYNCED','SYNCED','none','2026-01-01T12:00:00','idem-leg-1')"
        )
    else:
        conn.execute(
            "INSERT INTO index_sync_records (sync_id,source_id,version,target_action,dense_status,bm25_status,overall_status,error_message,updated_at) "
            "VALUES ('sync_leg','s_leg','1.0.0','publish','SYNCED','SYNCED','SYNCED',NULL,'2026-01-01T12:00:00')"
        )
    if with_orphan:
        conn.execute(
            "INSERT INTO index_sync_records (sync_id,source_id,version,target_action,dense_status,bm25_status,overall_status,error_message,updated_at) "
            "VALUES ('sync_orp','missing_parent','1.0.0','publish','SYNCED','SYNCED','SYNCED',NULL,'2026-01-01T12:00:00')"
        )
    conn.commit()
    conn.close()


def test_aud2_02_sqlite_fk_migration_fixtures_and_idempotency(tmp_path):
    # 1. Pre-remediation DB (no idempotency_key, no FK on audit/sync)
    db1 = tmp_path / "legacy_pre.db"
    _create_legacy_db_schema(db1, include_idempotency=False)
    s1 = CanonicalKnowledgeStore(db1)
    assert s1.check_foreign_keys_enabled() is True
    assert s1.list_sync_records()[0].updated_at == "2026-01-01T12:00:00"
    assert len(s1.get_audit_logs("s_leg")) == 1

    # 2. DB with idempotency_key added via ALTER TABLE (column at end after updated_at) -> NO column swap!
    db2 = tmp_path / "legacy_altered.db"
    _create_legacy_db_schema(db2, include_idempotency=True)
    s2 = CanonicalKnowledgeStore(db2)
    recs2 = s2.list_sync_records()
    assert len(recs2) == 1
    assert recs2[0].updated_at == "2026-01-01T12:00:00"
    assert recs2[0].idempotency_key == "idem-leg-1"
    assert recs2[0].error_message == "none"

    # 3. Partially migrated DB with leftover _fk_new temp table
    db3 = tmp_path / "legacy_partial.db"
    _create_legacy_db_schema(db3, include_idempotency=False, partial=True)
    s3 = CanonicalKnowledgeStore(db3)
    assert s3.list_sync_records()[0].updated_at == "2026-01-01T12:00:00"

    # 4. Re-opening migrated DB a second time is idempotent and preserves FKs without ON DELETE CASCADE
    s2_again = CanonicalKnowledgeStore(db2)
    fks = s2_again.get_foreign_key_constraints()
    for tbl in ("knowledge_versions", "knowledge_audit_logs", "index_sync_records"):
        assert len(fks[tbl]) == 1
        assert fks[tbl][0]["table"] == "knowledge_sources"
        assert str(fks[tbl][0]["on_delete"]).upper() != "CASCADE"
    assert s2_again.list_sync_records()[0].idempotency_key == "idem-leg-1"

    # 5. DB with orphan records fails safely without deleting records
    db5 = tmp_path / "legacy_orphan.db"
    _create_legacy_db_schema(db5, include_idempotency=False, with_orphan=True)
    with pytest.raises(RuntimeError, match="orphan"):
        CanonicalKnowledgeStore(db5)


def test_aud2_05_derivative_duplicate_validation_idempotency_and_concurrency(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = CanonicalKnowledgeStore(tmp_path / "lifecycle.db")
    svc = KnowledgeLifecycleService(store)

    svc.create_source(
        source_id="src_llm_orig",
        knowledge_id="k.llm",
        title="LLM Orig",
        knowledge_type="CONCEPT",
        domain="brand_management",
        category="cat",
        source_ref="llm.txt",
        chunks=[_chunk("c_orig", "LLM claim")],
        actor="llm",
        source_tier=KnowledgeSourceTier.LLM_GENERATED.value,
        origin_category=KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value,
        reliability_level=ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value,
    )

    # 1. Duplicate chunk_id and duplicate chunk hash rejected by default
    with pytest.raises(ValueError, match="Duplicate chunk_id"):
        svc.create_human_verified_derivative(
            "src_llm_orig",
            new_source_id="src_d_bad1",
            chunks=[_chunk("c1", "A"), _chunk("c1", "B")],
            actor="rev",
            reason="ok",
            evidence_ref="doc://1",
            source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
            origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE.value,
            reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
        )
    with pytest.raises(DuplicateContentError):
        svc.create_human_verified_derivative(
            "src_llm_orig",
            new_source_id="src_d_bad2",
            chunks=[_chunk("c1", "Same content"), _chunk("c2", "Same content")],
            actor="rev",
            reason="ok",
            evidence_ref="doc://1",
            source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
            origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE.value,
            reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
        )

    # 2. Idempotent retry returns existing derivative deterministically
    d1 = svc.create_human_verified_derivative(
        "src_llm_orig",
        new_source_id="src_d_ok",
        chunks=[_chunk("cd1", "Verified claim")],
        actor="rev",
        reason="ok",
        evidence_ref="doc://1",
        source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
        origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE.value,
        reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
        idempotency_key="deriv-1",
    )
    d1_retry = svc.create_human_verified_derivative(
        "src_llm_orig",
        new_source_id="src_d_ok",
        chunks=[_chunk("cd1", "Verified claim")],
        actor="rev",
        reason="ok",
        evidence_ref="doc://1",
        source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
        origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE.value,
        reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
        idempotency_key="deriv-1",
    )
    assert d1.source_id == d1_retry.source_id
    assert len(svc.list_versions("src_d_ok")) == 1
    assert d1.lifecycle_status == LifecycleStatus.PENDING_REVIEW

    # 3. Concurrent derivative creation with same new_source_id serializes cleanly
    def _conc(idx: int):
        try:
            res = svc.create_human_verified_derivative(
                "src_llm_orig",
                new_source_id="src_d_conc",
                chunks=[_chunk(f"cc_{idx}", f"Verified concurrent {idx}")],
                actor=f"rev_{idx}",
                reason="ok",
                evidence_ref="doc://2",
                source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
                origin_category=KnowledgeOriginCategory.ESTABLISHED_DOMAIN_KNOWLEDGE.value,
                reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
            )
            return ("OK", res.source_id)
        except ValueError:
            return ("CONFLICT", "src_d_conc")

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [f.result() for f in [pool.submit(_conc, 1), pool.submit(_conc, 2)]]
    assert sorted(o[0] for o in outcomes) == ["CONFLICT", "OK"]

    # 4. Metadata-only revision and restore_version preserve lineage
    svc.update_source(
        "src_d_ok",
        chunks=[_chunk("cd1", "Verified claim")],
        actor="rev",
        reason="metadata fix",
        metadata_revision=True,
    )
    rv = svc.restore_version("src_d_ok", target_version="1.0.0", actor="rev", reason="restore v1")
    assert rv.derived_from_source_id == "src_llm_orig"
    assert rv.active_version == "1.2.0"
