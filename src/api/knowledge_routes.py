from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
)
from src.rag.lifecycle import (
    InvalidLifecycleTransitionError,
    LifecyclePolicyError,
    SourceNotFoundError,
)
from src.rag.lifecycle_store import KnowledgeSourceRecord, LifecycleStatus
from src.rag.processing import KnowledgeIngestionPipeline
from src.rag.schemas import SourceMetadataInput
from src.rag.service import KnowledgeRAGService

ALLOWED_UPLOAD_EXTENSIONS = frozenset({".txt", ".md", ".csv", ".xlsx", ".docx", ".yaml"})
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


class LifecycleTransitionRequest(BaseModel):
    action: Literal[
        "submit_for_review",
        "verify",
        "publish",
        "deprecate",
        "archive",
        "soft_delete",
        "restore",
    ]
    actor: str = Field(default="web_operator", min_length=1, max_length=100)
    reason: str = Field(default="Lifecycle transition from Web UI", min_length=1, max_length=500)


def _validate_upload_filename(raw_name: str | None) -> str:
    name = (raw_name or "").strip()
    if not name or "\x00" in name or "/" in name or "\\" in name or ".." in name:
        raise HTTPException(status_code=400, detail="Invalid filename: path traversal or empty filename rejected.")
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext or 'none'}'. Allowed: {sorted(ALLOWED_UPLOAD_EXTENSIONS)}.",
        )
    return name


def _validate_upload_content(safe_name: str, raw_bytes: bytes) -> None:
    ext = Path(safe_name).suffix.lower()
    if ext in {".txt", ".md", ".csv", ".yaml"}:
        if raw_bytes.startswith((b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"#!")):
            raise HTTPException(
                status_code=400,
                detail=f"Rejected '{safe_name}': executable or script signature detected in text upload.",
            )
    elif ext in {".xlsx", ".docx"}:
        if not raw_bytes.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=400,
                detail=f"Rejected '{safe_name}': invalid OOXML archive header.",
            )


def create_knowledge_router(
    *,
    pipeline_getter: Callable[[], Any],
    data_dir_getter: Callable[[], Path],
) -> APIRouter:
    router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])

    def _service(*, create_if_missing: bool) -> KnowledgeRAGService | None:
        pipeline = pipeline_getter()
        base_dir = Path(data_dir_getter())
        lifecycle_db, _, _, _ = pipeline.retrieval_gateway.storage_paths(base_dir)
        if not create_if_missing and not lifecycle_db.exists():
            return None
        return pipeline.retrieval_gateway.create_rag_service(base_dir)

    def _list_all_sources(svc: KnowledgeRAGService, lifecycle_status: str | None = None) -> list[KnowledgeSourceRecord]:
        with svc.store._connect() as conn:
            if lifecycle_status:
                rows = conn.execute(
                    "SELECT * FROM knowledge_sources WHERE is_deleted = 0 AND lifecycle_status = ? ORDER BY updated_at DESC",
                    (lifecycle_status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM knowledge_sources WHERE is_deleted = 0 ORDER BY updated_at DESC"
                ).fetchall()
        return [KnowledgeSourceRecord.model_validate(dict(r)) for r in rows]

    @router.get("/status")
    async def knowledge_status() -> dict[str, Any]:
        pipeline = pipeline_getter()
        base_dir = Path(data_dir_getter())
        ret_cfg = (pipeline.settings or {}).get("retrieval") or {}
        bm25_name = str(ret_cfg.get("bm25_index_filename") or "bm25_index_v2.json")
        bm25_path = base_dir / "chromadb" / bm25_name
        svc = _service(create_if_missing=False)
        if svc is None:
            return {
                "rag_v2_enabled": pipeline.retrieval_gateway.is_rag_v2_enabled(),
                "lifecycle_db_exists": False,
                "total_sources": 0,
                "counts_by_status": {},
                "published_chunks": 0,
                "dense_bm25_sync_status": "UNINITIALIZED",
                "bm25_index_exists": bm25_path.exists(),
            }
        sources = _list_all_sources(svc)
        counts: dict[str, int] = {}
        for s in sources:
            counts[s.lifecycle_status] = counts.get(s.lifecycle_status, 0) + 1
        drift = svc.synchronizer.detect_drift()
        return {
            "rag_v2_enabled": pipeline.retrieval_gateway.is_rag_v2_enabled(),
            "lifecycle_db_exists": True,
            "total_sources": len(sources),
            "counts_by_status": counts,
            "published_chunks": len(svc.store.list_published_chunks()),
            "dense_bm25_sync_status": "DRIFTED" if drift.is_drifted else "SYNCED",
            "bm25_index_exists": bm25_path.exists(),
        }

    @router.get("/items")
    async def list_knowledge_items(
        q: str = Query(default=""),
        domain: str | None = Query(default=None),
        knowledge_type: str | None = Query(default=None),
        lifecycle_status: str | None = Query(default=None),
        verification_status: str | None = Query(default=None),
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        svc = _service(create_if_missing=False)
        if svc is None:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}
        sources = _list_all_sources(svc, lifecycle_status=lifecycle_status or None)
        q_norm = q.strip().lower()
        filtered = []
        for s in sources:
            if domain and s.domain != domain:
                continue
            if knowledge_type and s.knowledge_type != knowledge_type:
                continue
            if verification_status:
                is_ver = s.lifecycle_status in {LifecycleStatus.VERIFIED.value, LifecycleStatus.PUBLISHED.value}
                if verification_status == "verified" and not is_ver:
                    continue
                if verification_status == "unverified" and is_ver:
                    continue
            if q_norm:
                hay = f"{s.source_id} {s.knowledge_id} {s.title} {s.domain} {s.knowledge_type} {s.source_ref}".lower()
                if q_norm not in hay:
                    continue
            filtered.append(s)

        total = len(filtered)
        page = filtered[offset : offset + limit]
        return {
            "items": [
                {
                    "source_id": s.source_id,
                    "knowledge_id": s.knowledge_id,
                    "title": s.title,
                    "knowledge_type": s.knowledge_type,
                    "domain": s.domain,
                    "category": s.category,
                    "source_ref": s.source_ref,
                    "source_tier": s.source_tier,
                    "origin_category": s.origin_category,
                    "reliability_level": s.reliability_level,
                    "active_version": s.active_version,
                    "published_version": s.published_version,
                    "lifecycle_status": s.lifecycle_status,
                    "is_quarantined": s.lifecycle_status == LifecycleStatus.QUARANTINED.value
                    or s.source_tier == KnowledgeSourceTier.LLM_GENERATED.value,
                    "updated_at": s.updated_at,
                }
                for s in page
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @router.get("/items/{source_id}")
    async def get_knowledge_item(source_id: str) -> dict[str, Any]:
        svc = _service(create_if_missing=False)
        if svc is None:
            raise HTTPException(status_code=404, detail=f"Knowledge source '{source_id}' not found.")
        source = svc.store.get_source(source_id)
        if source is None:
            raise HTTPException(status_code=404, detail=f"Knowledge source '{source_id}' not found.")
        versions = svc.store.list_versions(source_id)
        active_ver = svc.store.get_version(source_id, source.active_version)
        audit_logs = svc.store.get_audit_logs(source_id=source_id)[:30]
        return {
            "source": source.model_dump(mode="json"),
            "chunks": active_ver.chunks if active_ver else [],
            "versions": [
                {
                    "version": v.version,
                    "lifecycle_status": v.lifecycle_status,
                    "content_hash": v.content_hash,
                    "chunk_count": len(v.chunks),
                    "created_at": v.created_at,
                    "created_by": v.created_by,
                    "reason": v.reason,
                }
                for v in versions
            ],
            "audit_logs": [a.model_dump(mode="json") for a in audit_logs],
        }

    @router.post("/upload")
    async def upload_knowledge(
        file: UploadFile = File(...),
        domain: str | None = Form(default=None),
        knowledge_type: str | None = Form(default=None),
        title: str | None = Form(default=None),
        source_tier: str = Form(default=KnowledgeSourceTier.INTERNAL_PROJECT_DATA.value),
        origin_category: str = Form(default=KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET.value),
        reliability_level: str = Form(default=ReliabilityLevel.INTERNAL_OPERATIONAL.value),
        actor: str = Form(default="web_operator"),
    ) -> dict[str, Any]:
        safe_name = _validate_upload_filename(file.filename)
        raw_bytes = await file.read()
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            )
        if not raw_bytes.strip():
            raise HTTPException(status_code=422, detail="Uploaded file is empty.")
        _validate_upload_content(safe_name, raw_bytes)

        svc = _service(create_if_missing=True)
        assert svc is not None

        stem_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(safe_name).stem).strip("_") or "upload"
        short_digest = hashlib.sha256(raw_bytes).hexdigest()[:8]
        source_id = f"{stem_slug}_{short_digest}"

        with tempfile.TemporaryDirectory(prefix="rag_upload_") as td:
            tmp_file = Path(td) / safe_name
            tmp_file.write_bytes(raw_bytes)

            try:
                meta_override = SourceMetadataInput(
                    knowledge_type=KnowledgeType(knowledge_type) if knowledge_type else None,
                    domain=MarketingDomain(domain) if domain else None,
                    source_tier=KnowledgeSourceTier(source_tier),
                    origin_category=KnowledgeOriginCategory(origin_category),
                    reliability_level=ReliabilityLevel(reliability_level),
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=f"Invalid metadata value: {exc}") from exc
            ingestor = KnowledgeIngestionPipeline()
            raw_doc = ingestor.extract(tmp_file)
            norm_doc = ingestor.normalize(raw_doc)
            classifications = ingestor.classify(norm_doc, metadata=meta_override)
            chunks = ingestor.chunk_and_enrich(norm_doc, classifications, source_id=source_id)

        if not chunks:
            raise HTTPException(status_code=422, detail="No valid chunks could be extracted from uploaded file.")

        first_prov = chunks[0].provenance

        created = svc.create_source(
            source_id=source_id,
            knowledge_id=first_prov.knowledge_id,
            title=(title or Path(safe_name).stem.replace("_", " ").title()).strip(),
            knowledge_type=first_prov.knowledge_type.value,
            domain=first_prov.domain.value,
            category=first_prov.category,
            source_ref=safe_name,
            chunks=chunks,
            actor=actor,
            reason=f"Uploaded via Web API ({safe_name})",
            source_tier=first_prov.source_tier.value,
            origin_category=first_prov.origin_category.value,
            reliability_level=first_prov.reliability_level.value,
        )
        return {
            "ok": True,
            "source_id": created.source_id,
            "knowledge_id": created.knowledge_id,
            "lifecycle_status": created.lifecycle_status,
            "chunk_count": len(chunks),
            "warnings": list(raw_doc.parser_warnings) + list(norm_doc.parser_warnings),
            "validation_errors": [],
        }

    @router.post("/items/{source_id}/transition")
    async def transition_knowledge_item(source_id: str, body: LifecycleTransitionRequest) -> dict[str, Any]:
        svc = _service(create_if_missing=False)
        if svc is None:
            raise HTTPException(status_code=404, detail=f"Knowledge source '{source_id}' not found.")
        try:
            if body.action == "submit_for_review":
                rec = svc.submit_for_review(source_id, actor=body.actor, reason=body.reason)
            elif body.action == "verify":
                rec = svc.verify_source(source_id, actor=body.actor, reason=body.reason)
            elif body.action == "publish":
                rec = svc.publish_source(source_id, actor=body.actor, reason=body.reason)
            elif body.action == "deprecate":
                rec = svc.deprecate_source(source_id, actor=body.actor, reason=body.reason)
            elif body.action == "archive":
                rec = svc.archive_source(source_id, actor=body.actor, reason=body.reason)
            elif body.action == "soft_delete":
                rec = svc.soft_delete_source(source_id, actor=body.actor, reason=body.reason)
            elif body.action == "restore":
                rec = svc.restore_source(source_id, actor=body.actor, reason=body.reason)
            else:
                raise HTTPException(status_code=400, detail=f"Unsupported action: {body.action}")
        except SourceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (InvalidLifecycleTransitionError, LifecyclePolicyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "ok": True,
            "source_id": rec.source_id,
            "lifecycle_status": rec.lifecycle_status,
            "published_version": rec.published_version,
            "active_version": rec.active_version,
        }

    @router.post("/reindex")
    async def reindex_knowledge() -> dict[str, Any]:
        svc = _service(create_if_missing=True)
        assert svc is not None
        report = svc.rebuild_indexes()
        return report.model_dump(mode="json")

    return router
