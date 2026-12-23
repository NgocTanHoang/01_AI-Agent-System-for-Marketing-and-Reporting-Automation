from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Any, Iterator

from pydantic import BaseModel, Field

from src.config import DATA_DIR
from src.core.utils.state_manager import redact_sensitive_text
from src.rag.citations import compute_chunk_content_hash
from src.rag.schemas import KnowledgeChunk, utc_now_iso

DEFAULT_LIFECYCLE_DB_PATH = DATA_DIR / "knowledge_lifecycle.db"


class LifecycleStatus(str, Enum):
    DRAFT = "DRAFT"
    QUARANTINED = "QUARANTINED"
    PENDING_REVIEW = "PENDING_REVIEW"
    VERIFIED = "VERIFIED"
    PUBLISHED = "PUBLISHED"
    DEPRECATED = "DEPRECATED"
    ARCHIVED = "ARCHIVED"
    REJECTED = "REJECTED"


class SyncStatus(str, Enum):
    PENDING = "PENDING"
    SYNCED = "SYNCED"
    FAILED = "FAILED"
    DRIFTED = "DRIFTED"


class KnowledgeSourceRecord(BaseModel):
    source_id: str
    knowledge_id: str
    title: str
    knowledge_type: str
    domain: str
    category: str
    source_ref: str
    source_uri: str | None = None
    source_tier: str
    origin_category: str
    reliability_level: str
    active_version: str
    published_version: str | None = None
    lifecycle_status: LifecycleStatus
    is_deleted: bool = False
    derived_from_source_id: str | None = None
    derived_from_version: str | None = None
    human_review_evidence_ref: str | None = None
    created_at: str
    updated_at: str


class KnowledgeVersionRecord(BaseModel):
    source_id: str
    version: str
    content_hash: str
    lifecycle_status: LifecycleStatus
    chunks: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str
    created_by: str
    reason: str


class AuditLogEntry(BaseModel):
    operation_id: str
    actor: str
    action: str
    source_id: str
    version: str
    previous_status: str | None = None
    new_status: str
    timestamp: str
    reason: str


class IndexSyncRecord(BaseModel):
    sync_id: str
    source_id: str
    version: str
    target_action: str
    dense_status: str
    bm25_status: str
    overall_status: SyncStatus
    error_message: str | None = None
    idempotency_key: str | None = None
    updated_at: str


class CanonicalKnowledgeStore:
    """SQLite canonical knowledge store holding sources, immutable versions, audit logs, and sync outbox."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_LIFECYCLE_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @staticmethod
    def _configure_connection(conn: sqlite3.Connection) -> None:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        fk_row = conn.execute("PRAGMA foreign_keys").fetchone()
        if fk_row is None or int(fk_row[0]) != 1:
            raise RuntimeError("SQLite foreign_keys enforcement could not be enabled.")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        try:
            self._configure_connection(conn)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Serialize multi-statement mutations with BEGIN IMMEDIATE and strict FK enforcement."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        in_tx = False
        try:
            self._configure_connection(conn)
            conn.execute("BEGIN IMMEDIATE")
            in_tx = True
            yield conn
            conn.execute("COMMIT")
            in_tx = False
        except Exception:
            if in_tx:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            raise
        finally:
            conn.close()

    @staticmethod
    def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        cols = {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS knowledge_sources (
                    source_id TEXT PRIMARY KEY,
                    knowledge_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    knowledge_type TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    category TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    source_uri TEXT,
                    source_tier TEXT NOT NULL,
                    origin_category TEXT NOT NULL,
                    reliability_level TEXT NOT NULL,
                    active_version TEXT NOT NULL,
                    published_version TEXT,
                    lifecycle_status TEXT NOT NULL,
                    is_deleted INTEGER NOT NULL DEFAULT 0,
                    derived_from_source_id TEXT,
                    derived_from_version TEXT,
                    human_review_evidence_ref TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_versions (
                    source_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    lifecycle_status TEXT NOT NULL,
                    chunks_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    idempotency_key TEXT,
                    PRIMARY KEY (source_id, version),
                    FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)
                );

                CREATE TABLE IF NOT EXISTS knowledge_audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    operation_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    previous_status TEXT,
                    new_status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)
                );

                CREATE TABLE IF NOT EXISTS index_sync_records (
                    sync_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    target_action TEXT NOT NULL,
                    dense_status TEXT NOT NULL,
                    bm25_status TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    error_message TEXT,
                    idempotency_key TEXT,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)
                );
                """
            )
            self._ensure_column(conn, "knowledge_sources", "derived_from_source_id", "TEXT")
            self._ensure_column(conn, "knowledge_sources", "derived_from_version", "TEXT")
            self._ensure_column(conn, "knowledge_sources", "human_review_evidence_ref", "TEXT")
            self._ensure_column(conn, "knowledge_versions", "idempotency_key", "TEXT")
            self._ensure_column(conn, "index_sync_records", "idempotency_key", "TEXT")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_kv_source_idempotency "
                "ON knowledge_versions(source_id, idempotency_key) WHERE idempotency_key IS NOT NULL"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_isr_idempotency "
                "ON index_sync_records(idempotency_key) WHERE idempotency_key IS NOT NULL"
            )
            self._ensure_foreign_keys_on_existing_tables(conn)

    @staticmethod
    def _ensure_foreign_keys_on_existing_tables(conn: sqlite3.Connection) -> None:
        """
        Non-destructively migrate legacy tables lacking FK constraints using explicit column mapping,
        row-count verification, SAVEPOINT rollback safety, and PRAGMA foreign_key_check.
        """
        table_specs: dict[str, tuple[tuple[str, ...], str]] = {
            "knowledge_audit_logs": (
                (
                    "id",
                    "operation_id",
                    "actor",
                    "action",
                    "source_id",
                    "version",
                    "previous_status",
                    "new_status",
                    "timestamp",
                    "reason",
                ),
                """
                CREATE TABLE knowledge_audit_logs_fk_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    operation_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    previous_status TEXT,
                    new_status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)
                )
                """,
            ),
            "index_sync_records": (
                (
                    "sync_id",
                    "source_id",
                    "version",
                    "target_action",
                    "dense_status",
                    "bm25_status",
                    "overall_status",
                    "error_message",
                    "idempotency_key",
                    "updated_at",
                ),
                """
                CREATE TABLE index_sync_records_fk_new (
                    sync_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    target_action TEXT NOT NULL,
                    dense_status TEXT NOT NULL,
                    bm25_status TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    error_message TEXT,
                    idempotency_key TEXT,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)
                )
                """,
            ),
        }
        for table, (target_cols, create_sql) in table_specs.items():
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            ).fetchone()
            if row is None:
                continue
            ddl = str(row["sql"] or "")
            if "FOREIGN KEY" in ddl.upper():
                conn.execute(f"DROP TABLE IF EXISTS {table}_fk_new")
                continue

            orphan_row = conn.execute(
                f"""
                SELECT COUNT(*) AS cnt
                FROM {table} c
                LEFT JOIN knowledge_sources p ON p.source_id = c.source_id
                WHERE p.source_id IS NULL
                """
            ).fetchone()
            if orphan_row is not None and int(orphan_row["cnt"]) > 0:
                raise RuntimeError(
                    f"Cannot add foreign key constraint to '{table}': {int(orphan_row['cnt'])} orphan row(s) detected."
                )

            existing_cols = {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            copy_cols = [col for col in target_cols if col in existing_cols]
            if not copy_cols:
                raise RuntimeError(f"Cannot migrate '{table}': no matching columns found.")
            col_sql = ", ".join(copy_cols)
            orig_count = int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}").fetchone()["cnt"])

            savepoint = f"fk_migrate_{table}"
            conn.execute(f"SAVEPOINT {savepoint}")
            try:
                conn.execute(f"DROP TABLE IF EXISTS {table}_fk_new")
                conn.execute(create_sql)
                conn.execute(f"INSERT INTO {table}_fk_new ({col_sql}) SELECT {col_sql} FROM {table}")
                new_count = int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}_fk_new").fetchone()["cnt"])
                if new_count != orig_count:
                    raise RuntimeError(
                        f"Row count mismatch migrating '{table}': expected {orig_count}, got {new_count}."
                    )
                conn.execute(f"DROP TABLE {table}")
                conn.execute(f"ALTER TABLE {table}_fk_new RENAME TO {table}")
                if table == "index_sync_records":
                    conn.execute(
                        "CREATE UNIQUE INDEX IF NOT EXISTS idx_isr_idempotency "
                        "ON index_sync_records(idempotency_key) WHERE idempotency_key IS NOT NULL"
                    )
                conn.execute(f"RELEASE SAVEPOINT {savepoint}")
            except Exception:
                conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise

        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_violations:
            raise RuntimeError(f"SQLite foreign_key_check failed after migration: {len(fk_violations)} violation(s).")

    @staticmethod
    def serialize_chunks(chunks: list[KnowledgeChunk | dict[str, Any]]) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []
        for idx, ch in enumerate(chunks):
            if isinstance(ch, KnowledgeChunk):
                meta = ch.provenance.to_chroma_metadata()
                text = ch.text
                chunk_id = ch.chunk_id
            else:
                chunk_id = str(ch["chunk_id"])
                text = str(ch.get("text") or ch.get("content") or "")
                meta = dict(ch.get("metadata") or {})
            meta["chunk_id"] = chunk_id
            serialized.append(
                {
                    "chunk_id": chunk_id,
                    "text": text,
                    "chunk_content_hash": compute_chunk_content_hash(text),
                    "chunk_index": meta.get("chunk_index", idx),
                    "metadata": meta,
                }
            )
        return serialized

    @staticmethod
    def _row_to_source(row: sqlite3.Row) -> KnowledgeSourceRecord:
        data = dict(row)
        data["is_deleted"] = bool(data["is_deleted"])
        data["lifecycle_status"] = LifecycleStatus(data["lifecycle_status"])
        return KnowledgeSourceRecord(**data)

    def get_source(self, source_id: str, *, conn: sqlite3.Connection | None = None) -> KnowledgeSourceRecord | None:
        if conn is not None:
            row = conn.execute("SELECT * FROM knowledge_sources WHERE source_id = ?", (source_id,)).fetchone()
        else:
            with self._connect() as c:
                row = c.execute("SELECT * FROM knowledge_sources WHERE source_id = ?", (source_id,)).fetchone()
        if row is None:
            return None
        return self._row_to_source(row)

    def get_version(
        self,
        source_id: str,
        version: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> KnowledgeVersionRecord | None:
        if conn is not None:
            row = conn.execute(
                "SELECT * FROM knowledge_versions WHERE source_id = ? AND version = ?",
                (source_id, version),
            ).fetchone()
        else:
            with self._connect() as c:
                row = c.execute(
                    "SELECT * FROM knowledge_versions WHERE source_id = ? AND version = ?",
                    (source_id, version),
                ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data.pop("idempotency_key", None)
        chunks = json.loads(data.pop("chunks_json"))
        return KnowledgeVersionRecord(
            **data,
            chunks=chunks,
        )

    def list_versions(self, source_id: str, *, conn: sqlite3.Connection | None = None) -> list[KnowledgeVersionRecord]:
        if conn is not None:
            rows = conn.execute(
                "SELECT * FROM knowledge_versions WHERE source_id = ? ORDER BY created_at ASC, rowid ASC",
                (source_id,),
            ).fetchall()
        else:
            with self._connect() as c:
                rows = c.execute(
                    "SELECT * FROM knowledge_versions WHERE source_id = ? ORDER BY created_at ASC, rowid ASC",
                    (source_id,),
                ).fetchall()
        out: list[KnowledgeVersionRecord] = []
        for row in rows:
            data = dict(row)
            data.pop("idempotency_key", None)
            chunks = json.loads(data.pop("chunks_json"))
            out.append(KnowledgeVersionRecord(**data, chunks=chunks))
        return out

    def append_audit_log(
        self,
        *,
        actor: str,
        action: str,
        source_id: str,
        version: str,
        previous_status: str | None,
        new_status: str,
        reason: str,
        conn: sqlite3.Connection | None = None,
    ) -> AuditLogEntry:
        entry = AuditLogEntry(
            operation_id=f"op_{uuid.uuid4().hex[:12]}",
            actor=redact_sensitive_text(actor),
            action=action,
            source_id=source_id,
            version=version,
            previous_status=previous_status,
            new_status=new_status,
            timestamp=utc_now_iso(),
            reason=redact_sensitive_text(reason),
        )
        params = (
            entry.operation_id,
            entry.actor,
            entry.action,
            entry.source_id,
            entry.version,
            entry.previous_status,
            entry.new_status,
            entry.timestamp,
            entry.reason,
        )
        sql = """
            INSERT INTO knowledge_audit_logs
            (operation_id, actor, action, source_id, version, previous_status, new_status, timestamp, reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        if conn is not None:
            conn.execute(sql, params)
        else:
            with self._connect() as c:
                c.execute(sql, params)
        return entry

    def get_audit_logs(self, source_id: str | None = None) -> list[AuditLogEntry]:
        with self._connect() as conn:
            if source_id:
                rows = conn.execute(
                    "SELECT * FROM knowledge_audit_logs WHERE source_id = ? ORDER BY id ASC",
                    (source_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM knowledge_audit_logs ORDER BY id ASC").fetchall()
        return [
            AuditLogEntry(
                operation_id=row["operation_id"],
                actor=row["actor"],
                action=row["action"],
                source_id=row["source_id"],
                version=row["version"],
                previous_status=row["previous_status"],
                new_status=row["new_status"],
                timestamp=row["timestamp"],
                reason=row["reason"],
            )
            for row in rows
        ]

    def get_pending_sync_record(
        self,
        *,
        source_id: str,
        version: str,
        target_action: str,
        idempotency_key: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> IndexSyncRecord | None:
        def _query(c: sqlite3.Connection) -> sqlite3.Row | None:
            if idempotency_key:
                row = c.execute(
                    "SELECT * FROM index_sync_records WHERE idempotency_key = ? LIMIT 1",
                    (idempotency_key,),
                ).fetchone()
                if row is not None:
                    return row
            return c.execute(
                """
                SELECT * FROM index_sync_records
                WHERE source_id = ? AND version = ? AND target_action = ? AND overall_status = 'PENDING'
                ORDER BY updated_at DESC LIMIT 1
                """,
                (source_id, version, target_action),
            ).fetchone()

        if conn is not None:
            row = _query(conn)
        else:
            with self._connect() as c:
                row = _query(c)
        return IndexSyncRecord(**dict(row)) if row is not None else None

    def upsert_sync_record(
        self,
        *,
        sync_id: str | None = None,
        source_id: str,
        version: str,
        target_action: str,
        dense_status: str,
        bm25_status: str,
        overall_status: SyncStatus,
        error_message: str | None = None,
        idempotency_key: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> IndexSyncRecord:
        if idempotency_key and sync_id is None:
            existing = self.get_pending_sync_record(
                source_id=source_id,
                version=version,
                target_action=target_action,
                idempotency_key=idempotency_key,
                conn=conn,
            )
            if existing is not None:
                return existing

        record = IndexSyncRecord(
            sync_id=sync_id or f"sync_{uuid.uuid4().hex[:12]}",
            source_id=source_id,
            version=version,
            target_action=target_action,
            dense_status=dense_status,
            bm25_status=bm25_status,
            overall_status=overall_status,
            error_message=redact_sensitive_text(error_message) if error_message else None,
            idempotency_key=idempotency_key,
            updated_at=utc_now_iso(),
        )
        sql = """
            INSERT INTO index_sync_records
            (sync_id, source_id, version, target_action, dense_status, bm25_status, overall_status, error_message, idempotency_key, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sync_id) DO UPDATE SET
                dense_status=excluded.dense_status,
                bm25_status=excluded.bm25_status,
                overall_status=excluded.overall_status,
                error_message=excluded.error_message,
                updated_at=excluded.updated_at
        """
        params = (
            record.sync_id,
            record.source_id,
            record.version,
            record.target_action,
            record.dense_status,
            record.bm25_status,
            record.overall_status.value,
            record.error_message,
            record.idempotency_key,
            record.updated_at,
        )
        if conn is not None:
            conn.execute(sql, params)
        else:
            with self._connect() as c:
                c.execute(sql, params)
        return record

    def list_sync_records(
        self,
        status: SyncStatus | None = None,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> list[IndexSyncRecord]:
        def _query(c: sqlite3.Connection) -> list[sqlite3.Row]:
            if status is not None:
                return c.execute(
                    "SELECT * FROM index_sync_records WHERE overall_status = ? ORDER BY updated_at ASC",
                    (status.value,),
                ).fetchall()
            return c.execute("SELECT * FROM index_sync_records ORDER BY updated_at ASC").fetchall()

        if conn is not None:
            rows = _query(conn)
        else:
            with self._connect() as c:
                rows = _query(c)
        return [IndexSyncRecord(**dict(r)) for r in rows]

    def list_pending_draft_sources(self) -> list[str]:
        """Return source_ids that have a live published_version while a newer draft/unverified active_version exists."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT source_id
                FROM knowledge_sources
                WHERE is_deleted = 0
                  AND published_version IS NOT NULL
                  AND active_version != published_version
                ORDER BY source_id ASC
                """
            ).fetchall()
        return [str(r["source_id"]) for r in rows]

    def list_published_chunks(self) -> list[dict[str, Any]]:
        """Return all chunks belonging to non-deleted sources whose published_version is PUBLISHED."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.source_id, s.knowledge_id, s.title, s.knowledge_type, s.domain, s.category,
                       s.source_ref, s.source_uri, s.source_tier, s.origin_category, s.reliability_level,
                       s.published_version, s.is_deleted,
                       v.lifecycle_status AS version_lifecycle_status, v.chunks_json
                FROM knowledge_sources s
                JOIN knowledge_versions v
                  ON v.source_id = s.source_id AND v.version = s.published_version
                WHERE s.is_deleted = 0
                  AND s.published_version IS NOT NULL
                  AND v.lifecycle_status = 'PUBLISHED'
                ORDER BY s.source_id ASC
                """
            ).fetchall()

        out: list[dict[str, Any]] = []
        for row in rows:
            chunks = json.loads(row["chunks_json"])
            for ch in chunks:
                meta = dict(ch.get("metadata") or {})
                meta.update(
                    {
                        "source_id": row["source_id"],
                        "knowledge_id": row["knowledge_id"],
                        "source": row["source_ref"],
                        "source_url": row["source_uri"] or "",
                        "knowledge_type": row["knowledge_type"],
                        "domain": row["domain"],
                        "category": row["category"],
                        "source_tier": row["source_tier"],
                        "origin_category": row["origin_category"],
                        "reliability_level": row["reliability_level"],
                        "version": row["published_version"],
                        "verification_status": "verified",
                        "lifecycle_status": row["version_lifecycle_status"],
                        "chunk_id": ch["chunk_id"],
                    }
                )
                out.append(
                    {
                        "chunk_id": ch["chunk_id"],
                        "text": ch["text"],
                        "chunk_content_hash": ch.get("chunk_content_hash") or compute_chunk_content_hash(ch["text"]),
                        "source_id": row["source_id"],
                        "version": row["published_version"],
                        "metadata": meta,
                    }
                )
        return out

    def build_chunk_lookup(self, *, include_historical: bool = True) -> dict[str, dict[str, Any]]:
        """Build chunk_id -> canonical chunk record mapping for CitationValidator."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.source_id, s.lifecycle_status AS source_status, s.is_deleted, s.published_version,
                       s.source_tier, s.origin_category, s.reliability_level,
                       v.version, v.lifecycle_status AS version_status, v.chunks_json
                FROM knowledge_sources s
                JOIN knowledge_versions v ON v.source_id = s.source_id
                ORDER BY v.created_at ASC
                """
            ).fetchall()

        lookup: dict[str, dict[str, Any]] = {}
        for row in rows:
            is_active_pub = (
                not bool(row["is_deleted"])
                and row["published_version"] is not None
                and row["version"] == row["published_version"]
                and row["version_status"] == LifecycleStatus.PUBLISHED.value
            )
            if not include_historical and not is_active_pub:
                continue
            ver_status = "verified" if is_active_pub else "unverified"
            effective_lifecycle = LifecycleStatus.ARCHIVED.value if bool(row["is_deleted"]) else row["version_status"]
            for ch in json.loads(row["chunks_json"]):
                lookup[ch["chunk_id"]] = {
                    "source_id": row["source_id"],
                    "text": ch["text"],
                    "chunk_content_hash": ch.get("chunk_content_hash") or compute_chunk_content_hash(ch["text"]),
                    "version": row["version"],
                    "verification_status": ver_status,
                    "lifecycle_status": effective_lifecycle,
                    "is_deleted": bool(row["is_deleted"]),
                    "source_tier": row["source_tier"],
                    "origin_category": row["origin_category"],
                    "reliability_level": row["reliability_level"],
                    "metadata": ch.get("metadata") or {},
                }
        return lookup

    def check_foreign_keys_enabled(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("PRAGMA foreign_keys").fetchone()
            return bool(row is not None and int(row[0]) == 1)

    def get_foreign_key_constraints(self) -> dict[str, list[dict[str, Any]]]:
        """Return actual SQLite foreign key constraints per child table via PRAGMA foreign_key_list."""
        out: dict[str, list[dict[str, Any]]] = {}
        with self._connect() as conn:
            for table in ("knowledge_versions", "knowledge_audit_logs", "index_sync_records"):
                rows = conn.execute(f"PRAGMA foreign_key_list({table})").fetchall()
                out[table] = [dict(r) for r in rows]
        return out

    def check_orphan_records(self) -> dict[str, int]:
        """Non-destructive diagnostic checking orphan child rows referencing missing knowledge_sources."""
        orphans: dict[str, int] = {}
        with self._connect() as conn:
            for table in ("knowledge_versions", "knowledge_audit_logs", "index_sync_records"):
                row = conn.execute(
                    f"""
                    SELECT COUNT(*) AS cnt
                    FROM {table} c
                    LEFT JOIN knowledge_sources p ON p.source_id = c.source_id
                    WHERE p.source_id IS NULL
                    """
                ).fetchone()
                orphans[table] = int(row["cnt"]) if row is not None else 0
        return orphans
