from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Sequence

import chromadb

from src.config import DATA_DIR, PROJECT_ROOT, load_pipeline_settings
from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
)
from src.core.knowledge.registry import MarketingDomainIntelligenceLayer
from src.rag.schemas import ChunkProvenance, KnowledgeChunk, utc_now_iso
from src.rag.service import KnowledgeRAGService
from src.rag.dense_retriever import select_dense_index

_PROTECTED_COLLECTIONS = frozenset({"brand_knowledge", "good_reports"})


def _chunk_text(text: str, *, max_chars: int = 550) -> list[str]:
    paragraphs = [p.strip() for p in (text or "").replace("\r\n", "\n").split("\n\n") if p.strip()]
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        if len(para) <= max_chars:
            if buf and len(buf) + len(para) + 2 <= max_chars:
                buf = f"{buf}\n\n{para}"
            else:
                if buf:
                    chunks.append(buf)
                buf = para
        else:
            if buf:
                chunks.append(buf)
                buf = ""
            for ln in [x.strip() for x in para.splitlines() if x.strip()]:
                if len(ln) <= max_chars:
                    chunks.append(ln)
                else:
                    for i in range(0, len(ln), max_chars):
                        chunks.append(ln[i : i + max_chars])
    if buf:
        chunks.append(buf)
    return chunks or [text.strip()]


def _infer_type_and_domain(filename: str, text: str) -> tuple[KnowledgeType, MarketingDomain]:
    lower = f"{filename} {text}".lower()
    if any(k in lower for k in ("playbook", "guideline", "strategy", "tone of voice")):
        kt = KnowledgeType.BEST_PRACTICE
    elif any(k in lower for k in ("trend", "xu hướng")):
        kt = KnowledgeType.PRINCIPLE
    else:
        kt = KnowledgeType.CASE_STUDY
    domain = MarketingDomainIntelligenceLayer.classify_query_domain(text)
    return kt, domain


def _protected_counts(chroma_dir: Path) -> dict[str, int | None]:
    if not chroma_dir.exists():
        return {"brand_knowledge": None, "good_reports": None}
    client = chromadb.PersistentClient(path=str(chroma_dir))
    names = {c.name for c in client.list_collections()}
    return {
        "brand_knowledge": client.get_collection("brand_knowledge").count() if "brand_knowledge" in names else None,
        "good_reports": client.get_collection("good_reports").count() if "good_reports" in names else None,
    }


def bootstrap_knowledge_v2(
    *,
    source_dir: Path = PROJECT_ROOT / "data" / "raw" / "marketing_content",
    output_dir: Path | None = None,
    collection_name: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Opt-in, idempotent bootstrap for marketing_knowledge_v2 + bm25_index_v2.json.
    Never modifies protected legacy collections (brand_knowledge, good_reports).
    """
    retrieval = load_pipeline_settings()["retrieval"]
    collection_name = collection_name or str(retrieval.get("collection_name") or "marketing_knowledge_v2")
    if collection_name in _PROTECTED_COLLECTIONS:
        raise ValueError(f"Refusing to bootstrap into protected legacy collection '{collection_name}'.")

    src_path = Path(source_dir)
    if not src_path.exists():
        raise FileNotFoundError(f"Source directory not found: '{src_path}'.")

    files = sorted([*src_path.glob("*.txt"), *src_path.glob("*.md")])
    base_dir = Path(output_dir) if output_dir is not None else DATA_DIR
    lifecycle_db = base_dir / "knowledge_lifecycle.db"
    chroma_dir = base_dir / "chromadb"
    bm25_path = chroma_dir / str(retrieval.get("bm25_index_filename") or "bm25_index_v2.json")

    embedding, collection_name, embedding_backend = select_dense_index(retrieval, collection_name)

    before_protected = _protected_counts(chroma_dir)

    if dry_run:
        return {
            "dry_run": True,
            "source_dir": str(src_path),
            "target_base_dir": str(base_dir),
            "collection_name": collection_name,
            "embedding_backend": embedding_backend,
            "discovered_files": [f.name for f in files],
            "protected_before": before_protected,
            "ingested": 0,
            "skipped": 0,
        }

    service = KnowledgeRAGService(
        lifecycle_db_path=lifecycle_db,
        chroma_db_path=chroma_dir,
        bm25_index_path=bm25_path,
        collection_name=collection_name,
        embedding_fn=embedding,
    )

    ingested = 0
    skipped = 0
    now_ts = utc_now_iso()

    for fpath in files:
        raw_text = fpath.read_text(encoding="utf-8", errors="replace").strip()
        if not raw_text:
            continue
        source_id = fpath.stem
        existing = service.store.get_source(source_id)
        if existing is not None and existing.published_version is not None:
            skipped += 1
            continue

        kt, domain = _infer_type_and_domain(fpath.name, raw_text)
        parts = _chunk_text(raw_text)
        chunks: list[KnowledgeChunk] = []
        for idx, part in enumerate(parts, start=1):
            cid = f"{source_id}::chunk_{idx:03d}"
            c_hash = hashlib.sha256(part.encode("utf-8")).hexdigest()
            prov = ChunkProvenance(
                knowledge_id=f"doc.{source_id}",
                source_id=source_id,
                knowledge_type=kt,
                domain=domain,
                category=f"{domain.value}_knowledge",
                source=fpath.name,
                version="1.0.0",
                reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL,
                verification_status="verified",
                created_at=now_ts,
                updated_at=now_ts,
                source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY,
                origin_category=KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET,
                chunk_id=cid,
                section_path=f"section_{idx:03d}",
                content_hash=c_hash,
                file_format=fpath.suffix.lstrip(".") or "txt",
                chunk_index=idx - 1,
                total_chunks=len(parts),
            )
            chunks.append(KnowledgeChunk(chunk_id=cid, text=part, provenance=prov))

        service.create_source(
            source_id=source_id,
            knowledge_id=f"doc.{source_id}",
            title=fpath.stem.replace("_", " ").title(),
            knowledge_type=kt.value,
            domain=domain.value,
            category=f"{domain.value}_knowledge",
            source_ref=fpath.name,
            chunks=chunks,
            actor="bootstrap_cli",
            reason="Bootstrap marketing_knowledge_v2",
            source_tier=KnowledgeSourceTier.COMPANY_REPORT_CASE_STUDY.value,
            origin_category=KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET.value,
            reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
        )
        service.submit_for_review(source_id, actor="bootstrap_cli", reason="Submit bootstrap")
        service.verify_source(source_id, actor="bootstrap_cli", reason="Verified source file")
        service.publish_source(source_id, actor="bootstrap_cli", reason="Published bootstrap")
        ingested += 1

    sync_report = service.rebuild_indexes()
    after_protected = _protected_counts(chroma_dir)
    if before_protected != after_protected:
        raise RuntimeError(f"Protected legacy collections mutated: before={before_protected}, after={after_protected}")

    return {
        "dry_run": False,
        "source_dir": str(src_path),
        "target_base_dir": str(base_dir),
        "collection_name": collection_name,
        "embedding_backend": embedding_backend,
        "ingested": ingested,
        "skipped": skipped,
        "published_chunks": len(service.store.list_published_chunks()),
        "sync_status": sync_report.overall_status.value,
        "protected_after": after_protected,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in idempotent bootstrap for RAG v2 marketing_knowledge_v2.")
    parser.add_argument("--source-dir", type=Path, default=PROJECT_ROOT / "data" / "raw" / "marketing_content")
    parser.add_argument("--output-dir", type=Path, default=None, help="Optional isolated target directory (defaults to DATA_DIR).")
    parser.add_argument("--collection-name", type=str, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    summary = bootstrap_knowledge_v2(
        source_dir=args.source_dir,
        output_dir=args.output_dir,
        collection_name=args.collection_name,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
