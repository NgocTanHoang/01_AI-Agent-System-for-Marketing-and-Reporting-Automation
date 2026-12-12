from __future__ import annotations

import hashlib
import json
from typing import Any

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    ReliabilityLevel,
)
from src.core.utils.state_manager import redact_sensitive_text
from src.rag.lifecycle_store import (
    AuditLogEntry,
    CanonicalKnowledgeStore,
    IndexSyncRecord,
    KnowledgeSourceRecord,
    KnowledgeVersionRecord,
    LifecycleStatus,
    SyncStatus,
)
from src.rag.schemas import KnowledgeChunk, utc_now_iso


class InvalidLifecycleTransitionError(ValueError):
    """Raised when an operation attempts a disallowed lifecycle state transition."""


class LifecyclePolicyError(ValueError):
    """Raised when provenance or quarantine policies forbid verify/publish."""


class SourceNotFoundError(KeyError):
    """Raised when a knowledge source or version cannot be found."""


class DuplicateContentError(ValueError):
    """Raised when a source or version contains duplicate chunk/version content disallowed by policy."""


ALLOWED_TRANSITIONS: dict[LifecycleStatus, set[LifecycleStatus]] = {
    LifecycleStatus.DRAFT: {
        LifecycleStatus.PENDING_REVIEW,
        LifecycleStatus.QUARANTINED,
        LifecycleStatus.ARCHIVED,
        LifecycleStatus.REJECTED,
    },
    LifecycleStatus.QUARANTINED: {
        LifecycleStatus.REJECTED,
        LifecycleStatus.ARCHIVED,
    },
    LifecycleStatus.PENDING_REVIEW: {
        LifecycleStatus.VERIFIED,
        LifecycleStatus.REJECTED,
        LifecycleStatus.QUARANTINED,
        LifecycleStatus.DRAFT,
    },
    LifecycleStatus.VERIFIED: {
        LifecycleStatus.PUBLISHED,
        LifecycleStatus.DEPRECATED,
        LifecycleStatus.ARCHIVED,
    },
    LifecycleStatus.PUBLISHED: {
        LifecycleStatus.DEPRECATED,
        LifecycleStatus.ARCHIVED,
    },
    LifecycleStatus.DEPRECATED: {
        LifecycleStatus.ARCHIVED,
        LifecycleStatus.PUBLISHED,
    },
    LifecycleStatus.ARCHIVED: {
        LifecycleStatus.DRAFT,
        LifecycleStatus.QUARANTINED,
    },
    LifecycleStatus.REJECTED: {
        LifecycleStatus.ARCHIVED,
    },
}


def _bump_minor_version(version: str) -> str:
    parts = version.strip().split(".")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.{int(parts[1]) + 1}.0"
    return f"{version}.1"


def _compute_version_hash(serialized_chunks: list[dict[str, Any]]) -> str:
    payload = json.dumps(
        [(c["chunk_id"], c["chunk_content_hash"]) for c in serialized_chunks],
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class KnowledgeLifecycleService:
    """
    Service-layer Knowledge Lifecycle Management:
    CRUD, immutable versioning, verification workflow, LLM quarantine, soft delete, restore, and audit logging.
    """

    def __init__(self, store: CanonicalKnowledgeStore, synchronizer: Any | None = None) -> None:
        self.store = store
        self.synchronizer = synchronizer

    @staticmethod
    def _is_llm_or_unverified_origin(source_tier: str, origin_category: str, reliability_level: str) -> bool:
        return (
            source_tier == KnowledgeSourceTier.LLM_GENERATED.value
            or origin_category == KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED.value
            or reliability_level == ReliabilityLevel.LLM_GENERATED_UNVERIFIED.value
        )

    @staticmethod
    def _validate_provenance_for_publish(source: KnowledgeSourceRecord, version_rec: KnowledgeVersionRecord) -> None:
        required = (
            source.source_id,
            source.knowledge_id,
            source.title,
            source.knowledge_type,
            source.domain,
            source.category,
            source.source_ref,
        )
        if any(not str(v or "").strip() for v in required):
            raise LifecyclePolicyError("Cannot verify/publish source with incomplete provenance metadata.")
        if not version_rec.chunks:
            raise LifecyclePolicyError("Cannot verify/publish source with zero chunks.")
        if KnowledgeLifecycleService._is_llm_or_unverified_origin(
            source.source_tier, source.origin_category, source.reliability_level
        ):
            raise LifecyclePolicyError(
                "LLM_GENERATED or UNVERIFIED_OR_LLM_GENERATED sources are quarantined and cannot be verified or published."
            )

    @classmethod
    def _enforce_quarantine_invariant(cls, source: KnowledgeSourceRecord, target_status: LifecycleStatus) -> None:
        if cls._is_llm_or_unverified_origin(source.source_tier, source.origin_category, source.reliability_level):
            if target_status not in {LifecycleStatus.QUARANTINED, LifecycleStatus.ARCHIVED, LifecycleStatus.REJECTED}:
                raise LifecyclePolicyError(
                    f"Quarantined provenance ({source.source_tier}/{source.origin_category}) cannot transition to '{target_status.value}'."
                )

    def create_source(
        self,
        *,
        source_id: str,
        knowledge_id: str,
        title: str,
        knowledge_type: str,
        domain: str,
        category: str,
        source_ref: str,
        chunks: list[KnowledgeChunk | dict[str, Any]],
        actor: str,
        reason: str = "Initial source creation",
        source_uri: str | None = None,
        source_tier: str = KnowledgeSourceTier.INTERNAL_PROJECT_DATA.value,
        origin_category: str = KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET.value,
        reliability_level: str = ReliabilityLevel.INTERNAL_OPERATIONAL.value,
        version: str = "1.0.0",
        allow_duplicate_chunks: bool = False,
    ) -> KnowledgeSourceRecord:
        if not chunks:
            raise ValueError("Cannot create knowledge source with empty chunks.")

        initial_status = (
            LifecycleStatus.QUARANTINED
            if self._is_llm_or_unverified_origin(source_tier, origin_category, reliability_level)
            else LifecycleStatus.DRAFT
        )
        now = utc_now_iso()
        serialized = self.store.serialize_chunks(chunks)
        self._validate_chunks_within_version(serialized, allow_duplicate_chunks=allow_duplicate_chunks)
        ver_hash = _compute_version_hash(serialized)
        safe_actor = redact_sensitive_text(actor)
        safe_reason = redact_sensitive_text(reason)

        with self.store.transaction() as conn:
            if self.store.get_source(source_id, conn=conn) is not None:
                raise ValueError(f"Source '{source_id}' already exists; use update_source() to create a new version.")
            conn.execute(
                """
                INSERT INTO knowledge_sources
                (source_id, knowledge_id, title, knowledge_type, domain, category, source_ref, source_uri,
                 source_tier, origin_category, reliability_level, active_version, published_version,
                 lifecycle_status, is_deleted, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    source_id,
                    knowledge_id,
                    title,
                    knowledge_type,
                    domain,
                    category,
                    source_ref,
                    source_uri,
                    source_tier,
                    origin_category,
                    reliability_level,
                    version,
                    None,
                    initial_status.value,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO knowledge_versions
                (source_id, version, content_hash, lifecycle_status, chunks_json, created_at, created_by, reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    version,
                    ver_hash,
                    initial_status.value,
                    json.dumps(serialized, ensure_ascii=False),
                    now,
                    safe_actor,
                    safe_reason,
                ),
            )
            self.store.append_audit_log(
                actor=safe_actor,
                action="create_source",
                source_id=source_id,
                version=version,
                previous_status=None,
                new_status=initial_status.value,
                reason=safe_reason,
                conn=conn,
            )
            created = self.store.get_source(source_id, conn=conn)
        assert created is not None
        return created

    @staticmethod
    def _validate_chunks_within_version(
        serialized: list[dict[str, Any]],
        *,
        allow_duplicate_chunks: bool = False,
    ) -> None:
        seen_ids: set[str] = set()
        seen_hashes: set[str] = set()
        for ch in serialized:
            cid = str(ch["chunk_id"])
            chash = str(ch["chunk_content_hash"])
            if cid in seen_ids:
                raise ValueError(f"Duplicate chunk_id '{cid}' within the same version.")
            seen_ids.add(cid)
            if not allow_duplicate_chunks and chash in seen_hashes:
                raise DuplicateContentError(
                    f"Duplicate chunk content hash '{chash[:12]}...' within the same version."
                )
            seen_hashes.add(chash)

    def _require_source(self, source_id: str, *, conn: Any | None = None) -> KnowledgeSourceRecord:
        src = self.store.get_source(source_id, conn=conn)
        if src is None:
            raise SourceNotFoundError(f"Unknown knowledge source: '{source_id}'")
        return src

    def _write_outbox_in_tx(
        self,
        conn: Any,
        *,
        source_id: str,
        version: str,
        action: str,
        idempotency_key: str | None = None,
    ) -> IndexSyncRecord:
        return self.store.upsert_sync_record(
            source_id=source_id,
            version=version,
            target_action=action,
            dense_status="PENDING",
            bm25_status="PENDING",
            overall_status=SyncStatus.PENDING,
            idempotency_key=idempotency_key,
            conn=conn,
        )

    def _transition(
        self,
        *,
        source_id: str,
        target_status: LifecycleStatus,
        actor: str,
        reason: str,
        action: str,
        set_published_version: str | None = None,
        clear_published: bool = False,
        soft_delete: bool | None = None,
        idempotency_key: str | None = None,
    ) -> KnowledgeSourceRecord:
        if not str(actor or "").strip() or not str(reason or "").strip():
            raise ValueError("Lifecycle transitions require non-empty actor and reason.")

        outbox_record: IndexSyncRecord | None = None
        safe_actor = redact_sensitive_text(actor)
        safe_reason = redact_sensitive_text(reason)

        with self.store.transaction() as conn:
            src = self._require_source(source_id, conn=conn)
            if target_status == LifecycleStatus.PUBLISHED and src.is_deleted:
                raise InvalidLifecycleTransitionError(
                    f"Cannot publish soft-deleted source '{source_id}'; restore first."
                )
            prev = src.lifecycle_status
            if target_status not in ALLOWED_TRANSITIONS.get(prev, set()):
                # Allow deprecate/archive if a live published_version exists while a draft is active
                if not (clear_published and src.published_version is not None and target_status in {LifecycleStatus.DEPRECATED, LifecycleStatus.ARCHIVED}):
                    raise InvalidLifecycleTransitionError(
                        f"Invalid lifecycle transition for '{source_id}': {prev.value} -> {target_status.value}"
                    )

            self._enforce_quarantine_invariant(src, target_status)

            ver_rec = self.store.get_version(source_id, src.active_version, conn=conn)
            assert ver_rec is not None
            if target_status in {LifecycleStatus.VERIFIED, LifecycleStatus.PUBLISHED}:
                self._validate_provenance_for_publish(src, ver_rec)

            now = utc_now_iso()
            resolved_pub_ver = (
                src.active_version
                if target_status == LifecycleStatus.PUBLISHED and set_published_version is None
                else set_published_version
            )
            new_pub_ver = None if clear_published else (resolved_pub_ver if resolved_pub_ver is not None else src.published_version)
            new_deleted = int(soft_delete) if soft_delete is not None else int(src.is_deleted)

            if target_status == LifecycleStatus.PUBLISHED and src.published_version and src.published_version != src.active_version:
                conn.execute(
                    """
                    UPDATE knowledge_versions
                    SET lifecycle_status = ?
                    WHERE source_id = ? AND version = ?
                    """,
                    (LifecycleStatus.DEPRECATED.value, source_id, src.published_version),
                )

            if clear_published and src.published_version and src.published_version != src.active_version:
                conn.execute(
                    """
                    UPDATE knowledge_versions
                    SET lifecycle_status = ?
                    WHERE source_id = ? AND version = ?
                    """,
                    (target_status.value, source_id, src.published_version),
                )

            conn.execute(
                """
                UPDATE knowledge_sources
                SET lifecycle_status = ?, published_version = ?, is_deleted = ?, updated_at = ?
                WHERE source_id = ?
                """,
                (target_status.value, new_pub_ver, new_deleted, now, source_id),
            )
            conn.execute(
                """
                UPDATE knowledge_versions
                SET lifecycle_status = ?
                WHERE source_id = ? AND version = ?
                """,
                (target_status.value, source_id, src.active_version),
            )

            self.store.append_audit_log(
                actor=safe_actor,
                action=action,
                source_id=source_id,
                version=src.active_version,
                previous_status=prev.value,
                new_status=target_status.value,
                reason=safe_reason,
                conn=conn,
            )

            needs_sync = (
                target_status == LifecycleStatus.PUBLISHED
                or target_status in {LifecycleStatus.DEPRECATED, LifecycleStatus.ARCHIVED}
                or bool(soft_delete)
                or clear_published
            )
            if needs_sync:
                sync_action = "publish" if target_status == LifecycleStatus.PUBLISHED else action
                outbox_record = self._write_outbox_in_tx(
                    conn,
                    source_id=source_id,
                    version=src.active_version,
                    action=sync_action,
                    idempotency_key=idempotency_key,
                )

            updated = self._require_source(source_id, conn=conn)

        if self.synchronizer is not None and outbox_record is not None:
            self.synchronizer.sync_source(
                source_id,
                outbox_record.version,
                action=outbox_record.target_action,
                sync_id=outbox_record.sync_id,
            )

        return updated

    def submit_for_review(self, source_id: str, *, actor: str, reason: str = "Submitted for review") -> KnowledgeSourceRecord:
        return self._transition(
            source_id=source_id,
            target_status=LifecycleStatus.PENDING_REVIEW,
            actor=actor,
            reason=reason,
            action="submit_for_review",
        )

    def verify_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self._transition(
            source_id=source_id,
            target_status=LifecycleStatus.VERIFIED,
            actor=actor,
            reason=reason,
            action="verify_source",
        )

    def reject_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self._transition(
            source_id=source_id,
            target_status=LifecycleStatus.REJECTED,
            actor=actor,
            reason=reason,
            action="reject_source",
        )

    def publish_source(
        self,
        source_id: str,
        *,
        actor: str,
        reason: str = "Published verified source",
        idempotency_key: str | None = None,
    ) -> KnowledgeSourceRecord:
        return self._transition(
            source_id=source_id,
            target_status=LifecycleStatus.PUBLISHED,
            actor=actor,
            reason=reason,
            action="publish_source",
            set_published_version=None,
            idempotency_key=idempotency_key,
        )

    def deprecate_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self._transition(
            source_id=source_id,
            target_status=LifecycleStatus.DEPRECATED,
            actor=actor,
            reason=reason,
            action="deprecate_source",
            clear_published=True,
        )

    def archive_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self._transition(
            source_id=source_id,
            target_status=LifecycleStatus.ARCHIVED,
            actor=actor,
            reason=reason,
            action="archive_source",
            clear_published=True,
        )

    def soft_delete_source(self, source_id: str, *, actor: str, reason: str) -> KnowledgeSourceRecord:
        return self._transition(
            source_id=source_id,
            target_status=LifecycleStatus.ARCHIVED,
            actor=actor,
            reason=reason,
            action="soft_delete",
            clear_published=True,
            soft_delete=True,
        )

    def restore_source(self, source_id: str, *, actor: str, reason: str = "Restored source") -> KnowledgeSourceRecord:
        src = self._require_source(source_id)
        if not src.is_deleted and src.lifecycle_status != LifecycleStatus.ARCHIVED:
            raise InvalidLifecycleTransitionError(f"Source '{source_id}' is not archived or soft-deleted.")
        target = (
            LifecycleStatus.QUARANTINED
            if self._is_llm_or_unverified_origin(src.source_tier, src.origin_category, src.reliability_level)
            else LifecycleStatus.DRAFT
        )
        return self._transition(
            source_id=source_id,
            target_status=target,
            actor=actor,
            reason=reason,
            action="restore_source",
            soft_delete=False,
        )

    def update_source(
        self,
        source_id: str,
        *,
        chunks: list[KnowledgeChunk | dict[str, Any]],
        actor: str,
        reason: str,
        new_version: str | None = None,
        idempotency_key: str | None = None,
        allow_duplicate_chunks: bool = False,
        allow_duplicate_content: bool = False,
        metadata_revision: bool = False,
        expected_active_version: str | None = None,
        _force_quarantine: bool = False,
    ) -> KnowledgeSourceRecord:
        if not chunks:
            raise ValueError("Cannot update source with empty chunks.")
        now = utc_now_iso()
        serialized = self.store.serialize_chunks(chunks)
        self._validate_chunks_within_version(serialized, allow_duplicate_chunks=allow_duplicate_chunks)
        ver_hash = _compute_version_hash(serialized)
        safe_actor = redact_sensitive_text(actor)
        safe_reason = redact_sensitive_text(reason)

        with self.store.transaction() as conn:
            src = self._require_source(source_id, conn=conn)
            if idempotency_key:
                existing_idem = conn.execute(
                    "SELECT version FROM knowledge_versions WHERE source_id = ? AND idempotency_key = ? LIMIT 1",
                    (source_id, idempotency_key),
                ).fetchone()
                if existing_idem is not None:
                    return src

            if expected_active_version is not None and src.active_version != expected_active_version:
                raise ValueError(
                    f"Concurrent update conflict for '{source_id}': expected active_version '{expected_active_version}', "
                    f"found '{src.active_version}'."
                )

            active_ver = self.store.get_version(source_id, src.active_version, conn=conn)
            if (
                active_ver is not None
                and active_ver.content_hash == ver_hash
                and not allow_duplicate_content
                and not metadata_revision
            ):
                raise DuplicateContentError(
                    f"Version content is identical to active version '{src.active_version}' for source '{source_id}'. "
                    "Pass metadata_revision=True or allow_duplicate_content=True for intentional revisions."
                )

            target_version = new_version or _bump_minor_version(src.active_version)
            if self.store.get_version(source_id, target_version, conn=conn) is not None:
                raise ValueError(f"Version '{target_version}' already exists for source '{source_id}'.")

            new_status = (
                LifecycleStatus.QUARANTINED
                if _force_quarantine or self._is_llm_or_unverified_origin(src.source_tier, src.origin_category, src.reliability_level)
                else LifecycleStatus.DRAFT
            )
            conn.execute(
                """
                INSERT INTO knowledge_versions
                (source_id, version, content_hash, lifecycle_status, chunks_json, created_at, created_by, reason, idempotency_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    target_version,
                    ver_hash,
                    new_status.value,
                    json.dumps(serialized, ensure_ascii=False),
                    now,
                    safe_actor,
                    safe_reason,
                    idempotency_key,
                ),
            )
            conn.execute(
                """
                UPDATE knowledge_sources
                SET active_version = ?, lifecycle_status = ?, updated_at = ?
                WHERE source_id = ?
                """,
                (target_version, new_status.value, now, source_id),
            )
            self.store.append_audit_log(
                actor=safe_actor,
                action="update_source",
                source_id=source_id,
                version=target_version,
                previous_status=src.lifecycle_status.value,
                new_status=new_status.value,
                reason=safe_reason,
                conn=conn,
            )
            return self._require_source(source_id, conn=conn)

    def restore_version(
        self,
        source_id: str,
        *,
        target_version: str,
        actor: str,
        reason: str,
        new_version: str | None = None,
    ) -> KnowledgeSourceRecord:
        old_ver = self.store.get_version(source_id, target_version)
        if old_ver is None:
            raise SourceNotFoundError(f"Version '{target_version}' not found for source '{source_id}'.")
        force_quarantine = old_ver.lifecycle_status in {
            LifecycleStatus.QUARANTINED,
            LifecycleStatus.REJECTED,
        }
        return self.update_source(
            source_id,
            chunks=old_ver.chunks,
            actor=actor,
            reason=f"Restored from v{target_version}: {reason}",
            new_version=new_version,
            allow_duplicate_chunks=True,
            allow_duplicate_content=True,
            _force_quarantine=force_quarantine,
        )

    def create_human_verified_derivative(
        self,
        source_id: str,
        *,
        new_source_id: str,
        chunks: list[KnowledgeChunk | dict[str, Any]],
        actor: str,
        reason: str,
        evidence_ref: str,
        source_tier: str,
        origin_category: str,
        reliability_level: str,
        title: str | None = None,
        source_ref: str | None = None,
        source_uri: str | None = None,
        version: str = "1.0.0",
        allow_duplicate_chunks: bool = False,
        idempotency_key: str | None = None,
    ) -> KnowledgeSourceRecord:
        """
        Create a new human-verified derivative source from a quarantined LLM_GENERATED source.
        Preserves the original source and its provenance immutably in QUARANTINED, requires explicit
        actor/reason/evidence_ref, enforces within-version chunk validation, and places the
        derivative in PENDING_REVIEW (never auto-published).
        """
        if not str(actor or "").strip() or not str(reason or "").strip() or not str(evidence_ref or "").strip():
            raise ValueError("Human verification derivative requires non-empty actor, reason, and evidence_ref.")
        if not chunks:
            raise ValueError("Cannot create derivative source with empty chunks.")
        if self._is_llm_or_unverified_origin(source_tier, origin_category, reliability_level):
            raise LifecyclePolicyError(
                "Human-verified derivative must carry verified/established non-LLM provenance."
            )

        now = utc_now_iso()
        serialized = self.store.serialize_chunks(chunks)
        self._validate_chunks_within_version(serialized, allow_duplicate_chunks=allow_duplicate_chunks)
        ver_hash = _compute_version_hash(serialized)
        safe_actor = redact_sensitive_text(actor)
        safe_reason = redact_sensitive_text(reason)
        safe_evidence = redact_sensitive_text(evidence_ref)

        with self.store.transaction() as conn:
            orig = self._require_source(source_id, conn=conn)
            if idempotency_key:
                existing_idem = conn.execute(
                    "SELECT version FROM knowledge_versions WHERE source_id = ? AND idempotency_key = ? LIMIT 1",
                    (new_source_id, idempotency_key),
                ).fetchone()
                if existing_idem is not None:
                    return self._require_source(new_source_id, conn=conn)

            if self.store.get_source(new_source_id, conn=conn) is not None:
                raise ValueError(f"Derivative source '{new_source_id}' already exists.")

            conn.execute(
                """
                INSERT INTO knowledge_sources
                (source_id, knowledge_id, title, knowledge_type, domain, category, source_ref, source_uri,
                 source_tier, origin_category, reliability_level, active_version, published_version,
                 lifecycle_status, is_deleted, derived_from_source_id, derived_from_version,
                 human_review_evidence_ref, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                """,
                (
                    new_source_id,
                    f"{orig.knowledge_id}.verified",
                    title or f"{orig.title} (Human Verified)",
                    orig.knowledge_type,
                    orig.domain,
                    orig.category,
                    source_ref or orig.source_ref,
                    source_uri if source_uri is not None else orig.source_uri,
                    source_tier,
                    origin_category,
                    reliability_level,
                    version,
                    None,
                    LifecycleStatus.PENDING_REVIEW.value,
                    orig.source_id,
                    orig.active_version,
                    safe_evidence,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO knowledge_versions
                (source_id, version, content_hash, lifecycle_status, chunks_json, created_at, created_by, reason, idempotency_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_source_id,
                    version,
                    ver_hash,
                    LifecycleStatus.PENDING_REVIEW.value,
                    json.dumps(serialized, ensure_ascii=False),
                    now,
                    safe_actor,
                    safe_reason,
                    idempotency_key,
                ),
            )
            self.store.append_audit_log(
                actor=safe_actor,
                action="human_verified_derivative_created",
                source_id=orig.source_id,
                version=orig.active_version,
                previous_status=orig.lifecycle_status.value,
                new_status=orig.lifecycle_status.value,
                reason=f"Derivative '{new_source_id}' created (evidence={safe_evidence}): {safe_reason}",
                conn=conn,
            )
            self.store.append_audit_log(
                actor=safe_actor,
                action="create_human_verified_derivative",
                source_id=new_source_id,
                version=version,
                previous_status=None,
                new_status=LifecycleStatus.PENDING_REVIEW.value,
                reason=f"Derived from '{orig.source_id}' v{orig.active_version} (evidence={safe_evidence}): {safe_reason}",
                conn=conn,
            )
            created = self.store.get_source(new_source_id, conn=conn)
        assert created is not None
        return created

    def get_source(self, source_id: str) -> KnowledgeSourceRecord | None:
        return self.store.get_source(source_id)

    def list_versions(self, source_id: str) -> list[KnowledgeVersionRecord]:
        return self.store.list_versions(source_id)

    def get_audit_logs(self, source_id: str | None = None) -> list[AuditLogEntry]:
        return self.store.get_audit_logs(source_id=source_id)
