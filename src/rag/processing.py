from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import unicodedata
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import chromadb

from src.core.knowledge.registry import MarketingDomainIntelligenceLayer
from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
    VerificationStatus,
)
from src.rag.parsers import DocumentParserRegistry, ParserError
from src.rag.schemas import (
    ChunkProvenance,
    IndexResult,
    IngestionRecord,
    IngestionStatus,
    KnowledgeChunk,
    NormalizedDocument,
    ParsedSection,
    RawDocument,
    SourceMetadataInput,
    utc_now_iso,
)
from src.vector_db import (
    CHANNEL_KEYWORDS,
    PRODUCT_LINE_KEYWORDS,
    SimpleHashEmbeddingFunction,
    TONE_OF_VOICE_KEYWORDS,
    _detect_primary_tag,
)

logger = logging.getLogger("rag_processing")

_PROTECTED_LEGACY_COLLECTIONS = frozenset({"brand_knowledge", "good_reports"})


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _detect_language(text: str) -> str:
    vi_chars = re.findall(r"[ăâđêôơưáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]", text.lower())
    return "vi" if len(vi_chars) >= 3 else "en"


def _infer_knowledge_type(text: str, file_format: str) -> KnowledgeType:
    if file_format in {"csv", "xlsx"}:
        return KnowledgeType.CASE_STUDY
    lower = text.lower()
    if any(kw in lower for kw in ("guideline", "playbook", "tone of voice", "tone-of-voice", "best practice", "khuyến nghị")):
        return KnowledgeType.BEST_PRACTICE
    if any(kw in lower for kw in ("case study", "chiến dịch", "campaign", "review", "feedback")):
        return KnowledgeType.CASE_STUDY
    return KnowledgeType.CONCEPT


def _infer_category(file_format: str, domain: MarketingDomain) -> str:
    if file_format in {"csv", "xlsx"}:
        return "tabular_marketing_data"
    if file_format in {"docx", "md"}:
        return "structured_marketing_document"
    return f"{domain.value}_knowledge"


class BaseKnowledgeIndexer(ABC):
    """Abstract target indexer for Milestone 1 (staging / in-memory / isolated ChromaDB)."""

    collection_name: str
    index_mode: str

    @abstractmethod
    def has_content_hash(self, content_hash: str, normalized_hash: str) -> bool: ...

    @abstractmethod
    def upsert_chunks(self, chunks: list[KnowledgeChunk]) -> None: ...

    @abstractmethod
    def record_ingestion(self, record: IngestionRecord) -> None: ...

    @abstractmethod
    def count(self) -> int: ...


class InMemoryStagingIndexer(BaseKnowledgeIndexer):
    """Zero-disk staging indexer for unit testing and dry-run validation."""

    def __init__(self, collection_name: str = "in_memory_staging") -> None:
        self.collection_name = collection_name
        self.index_mode = "in_memory_staging"
        self.chunks: dict[str, KnowledgeChunk] = {}
        self.records: list[IngestionRecord] = []
        self._seen_hashes: set[str] = set()

    def has_content_hash(self, content_hash: str, normalized_hash: str) -> bool:
        return content_hash in self._seen_hashes or normalized_hash in self._seen_hashes

    def upsert_chunks(self, chunks: list[KnowledgeChunk]) -> None:
        for chunk in chunks:
            self.chunks[chunk.chunk_id] = chunk

    def record_ingestion(self, record: IngestionRecord) -> None:
        self.records.append(record)
        if record.status == IngestionStatus.SUCCESS:
            if record.content_hash:
                self._seen_hashes.add(record.content_hash)
            if record.normalized_hash:
                self._seen_hashes.add(record.normalized_hash)

    def count(self) -> int:
        return len(self.chunks)


class StagedChromaIndexer(BaseKnowledgeIndexer):
    """Isolated ChromaDB v2 staging indexer; strictly forbids writing to legacy collections."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        collection_name: str = "marketing_knowledge_v2_staging",
        embedding_fn: Any | None = None,
    ) -> None:
        if collection_name in _PROTECTED_LEGACY_COLLECTIONS:
            raise ValueError(
                f"Collection '{collection_name}' is protected legacy storage and cannot be modified by Milestone 1 indexer."
            )
        self.db_path = Path(db_path)
        self.collection_name = collection_name
        self.index_mode = "chromadb_staging"
        os.makedirs(self.db_path, exist_ok=True)
        self.manifest_path = self.db_path / f"{collection_name}_manifest.json"
        self._client = chromadb.PersistentClient(path=str(self.db_path))
        self._embedding_fn = embedding_fn or SimpleHashEmbeddingFunction()
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            embedding_function=self._embedding_fn,
        )
        self._manifest = self._load_manifest()

    def _load_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.exists():
            return {"collection_name": self.collection_name, "hashes": {}, "records": []}
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("hashes", {})
                data.setdefault("records", [])
                return data
        except Exception:
            pass
        return {"collection_name": self.collection_name, "hashes": {}, "records": []}

    def _save_manifest(self) -> None:
        self.manifest_path.write_text(
            json.dumps(self._manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def has_content_hash(self, content_hash: str, normalized_hash: str) -> bool:
        hashes = self._manifest.get("hashes", {})
        return content_hash in hashes or normalized_hash in hashes

    def upsert_chunks(self, chunks: list[KnowledgeChunk]) -> None:
        if not chunks:
            return
        self._collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.provenance.to_chroma_metadata() for c in chunks],
        )

    def record_ingestion(self, record: IngestionRecord) -> None:
        if record.status == IngestionStatus.SUCCESS:
            if record.content_hash:
                self._manifest["hashes"][record.content_hash] = record.source_id
            if record.normalized_hash:
                self._manifest["hashes"][record.normalized_hash] = record.source_id
        payload = record.model_dump(mode="json", exclude={"chunks"})
        self._manifest["records"].append(payload)
        self._save_manifest()

    def count(self) -> int:
        return self._collection.count()


class KnowledgeIngestionPipeline:
    """
    8-stage deterministic ingestion pipeline:
    Source -> Extraction -> Normalization -> Classification -> Validation -> Chunking -> Metadata Enrichment -> Indexing
    """

    def __init__(
        self,
        *,
        parser_registry: DocumentParserRegistry | None = None,
        indexer: BaseKnowledgeIndexer | None = None,
        prose_chunk_size: int = 500,
        prose_overlap: int = 50,
        section_chunk_size: int = 600,
        section_overlap: int = 80,
        max_table_chars: int = 1200,
    ) -> None:
        self.parser_registry = parser_registry or DocumentParserRegistry()
        self.indexer = indexer or InMemoryStagingIndexer()
        self.prose_chunk_size = prose_chunk_size
        self.prose_overlap = prose_overlap
        self.section_chunk_size = section_chunk_size
        self.section_overlap = section_overlap
        self.max_table_chars = max_table_chars

    @staticmethod
    def compute_source_id(source_path: str | Path) -> str:
        canonical = Path(source_path).name.strip().lower()
        return _sha256_text(canonical)[:16]

    @staticmethod
    def _normalize_text(text: str) -> str:
        nfc = unicodedata.normalize("NFC", text or "")
        lines = [line.rstrip() for line in nfc.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        collapsed = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
        return collapsed.strip()

    def extract(self, source_path: str | Path) -> RawDocument:
        return self.parser_registry.parse(source_path)

    def normalize(self, raw_doc: RawDocument) -> NormalizedDocument:
        normalized_sections: list[ParsedSection] = []
        for sec in raw_doc.sections:
            norm_content = self._normalize_text(sec.content)
            if not norm_content:
                continue
            normalized_sections.append(
                sec.model_copy(
                    update={
                        "section_path": self._normalize_text(sec.section_path) or raw_doc.source_name,
                        "heading": self._normalize_text(sec.heading),
                        "content": norm_content,
                    }
                )
            )
        joined = "\n\n".join(sec.content for sec in normalized_sections)
        if not joined.strip():
            raise ValueError(f"Document '{raw_doc.source_name}' has no content remaining after normalization.")
        warnings = list(raw_doc.parser_warnings)
        from src.rag.sanitization import detect_prompt_injection

        injection_hits = detect_prompt_injection(joined)
        if injection_hits:
            warnings.append(
                f"Potential indirect prompt injection pattern detected: {', '.join(injection_hits)}"
            )
        return NormalizedDocument(
            source_path=raw_doc.source_path,
            source_name=raw_doc.source_name,
            file_format=raw_doc.file_format,
            content_hash=raw_doc.content_hash,
            normalized_hash=_sha256_text(joined),
            sections=normalized_sections,
            normalized_text=joined,
            parser_warnings=warnings,
        )

    def classify(
        self,
        norm_doc: NormalizedDocument,
        *,
        metadata: SourceMetadataInput | None = None,
    ) -> list[dict[str, Any]]:
        now = utc_now_iso()
        inferred_domain = MarketingDomainIntelligenceLayer.classify_query_domain(
            f"{norm_doc.source_name}\n{norm_doc.normalized_text[:1500]}"
        )
        inferred_type = _infer_knowledge_type(norm_doc.normalized_text, norm_doc.file_format)
        inferred_lang = _detect_language(norm_doc.normalized_text)

        section_classifications: list[dict[str, Any]] = []
        for sec in norm_doc.sections:
            if sec.kind == "yaml_knowledge_item" and isinstance(sec.structured_item, dict):
                item = sec.structured_item
                section_classifications.append(
                    {
                        "knowledge_id": item["knowledge_id"],
                        "knowledge_type": KnowledgeType(item["knowledge_type"]),
                        "domain": MarketingDomain(item["domain"]),
                        "category": item["category"],
                        "source": item["source"],
                        "source_url": item.get("source_url"),
                        "version": item.get("version", "1.0.0"),
                        "reliability_level": ReliabilityLevel(item["reliability_level"]),
                        "source_tier": KnowledgeSourceTier(item["source_tier"]),
                        "origin_category": KnowledgeOriginCategory(item["origin_category"]),
                        "verification_status": VerificationStatus(item["verification_status"]),
                        "language": item.get("language", "en"),
                        "created_at": item.get("publication_date") or now,
                        "updated_at": item.get("last_verified_at") or now,
                    }
                )
            else:
                domain = metadata.domain if metadata and metadata.domain is not None else inferred_domain
                k_type = metadata.knowledge_type if metadata and metadata.knowledge_type is not None else inferred_type
                k_id = (
                    metadata.knowledge_id
                    if metadata and metadata.knowledge_id
                    else f"doc.{Path(norm_doc.source_name).stem.lower().replace(' ', '_')}"
                )
                section_classifications.append(
                    {
                        "knowledge_id": k_id,
                        "knowledge_type": k_type,
                        "domain": domain,
                        "category": (metadata.category if metadata and metadata.category else _infer_category(norm_doc.file_format, domain)),
                        "source": (metadata.source if metadata and metadata.source else norm_doc.source_name),
                        "source_url": metadata.source_url if metadata else None,
                        "version": metadata.version if metadata else "1.0.0",
                        "reliability_level": (
                            metadata.reliability_level
                            if metadata and metadata.reliability_level is not None
                            else ReliabilityLevel.INTERNAL_OPERATIONAL
                        ),
                        "source_tier": (
                            metadata.source_tier
                            if metadata and metadata.source_tier is not None
                            else KnowledgeSourceTier.INTERNAL_PROJECT_DATA
                        ),
                        "origin_category": (
                            metadata.origin_category
                            if metadata and metadata.origin_category is not None
                            else KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET
                        ),
                        "verification_status": (
                            metadata.verification_status
                            if metadata and metadata.verification_status is not None
                            else VerificationStatus.PENDING_REVIEW
                        ),
                        "language": (metadata.language if metadata and metadata.language else inferred_lang),
                        "created_at": (metadata.created_at if metadata and metadata.created_at else now),
                        "updated_at": (metadata.updated_at if metadata and metadata.updated_at else now),
                    }
                )
        return section_classifications

    @staticmethod
    def _split_sliding(text: str, chunk_size: int, overlap: int) -> list[str]:
        if len(text) <= chunk_size:
            return [text]
        chunks: list[str] = []
        step = max(chunk_size - overlap, 1)
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            slice_text = text[start:end].strip()
            if slice_text:
                chunks.append(slice_text)
            if end >= len(text):
                break
            start += step
        return chunks

    def _chunk_section(self, section: ParsedSection) -> list[str]:
        if section.kind == "yaml_knowledge_item":
            return [section.content]

        if section.kind in {"csv_table", "xlsx_sheet", "docx_table"}:
            if len(section.content) <= self.max_table_chars:
                return [section.content]
            lines = section.content.splitlines()
            header_lines = [line for line in lines[:3] if line.strip()]
            body_lines = lines[len(header_lines) :]
            if not body_lines:
                return [section.content]
            header_block = "\n".join(header_lines)
            groups: list[str] = []
            current: list[str] = [header_block]
            current_len = len(header_block)
            for row_line in body_lines:
                if current_len + len(row_line) + 1 > self.max_table_chars and len(current) > 1:
                    groups.append("\n".join(current))
                    current = [header_block, row_line]
                    current_len = len(header_block) + len(row_line) + 1
                else:
                    current.append(row_line)
                    current_len += len(row_line) + 1
            if len(current) > 1 or not groups:
                groups.append("\n".join(current))
            return groups

        if section.kind in {"markdown_section", "docx_paragraph"}:
            prefix = f"[Section: {section.section_path}]\n"
            paragraphs = [p.strip() for p in section.content.split("\n\n") if p.strip()]
            out: list[str] = []
            buf = ""
            for para in paragraphs:
                candidate = f"{buf}\n\n{para}".strip() if buf else para
                if len(prefix) + len(candidate) <= self.section_chunk_size:
                    buf = candidate
                else:
                    if buf:
                        out.append(f"{prefix}{buf}")
                    if len(prefix) + len(para) <= self.section_chunk_size:
                        buf = para
                    else:
                        for sub in self._split_sliding(para, max(self.section_chunk_size - len(prefix), 120), self.section_overlap):
                            out.append(f"{prefix}{sub}")
                        buf = ""
            if buf:
                out.append(f"{prefix}{buf}")
            return out

        # Default prose (.txt)
        paragraphs = [p.strip() for p in section.content.split("\n\n") if p.strip()]
        chunks: list[str] = []
        for para in paragraphs:
            chunks.extend(self._split_sliding(para, self.prose_chunk_size, self.prose_overlap))
        return [c for c in chunks if len(c.strip()) >= 15] or ([section.content] if section.content.strip() else [])

    def chunk_and_enrich(
        self,
        norm_doc: NormalizedDocument,
        classifications: list[dict[str, Any]],
        *,
        source_id: str,
    ) -> list[KnowledgeChunk]:
        raw_pairs: list[tuple[ParsedSection, dict[str, Any], str]] = []
        for sec, cls_meta in zip(norm_doc.sections, classifications):
            for chunk_text in self._chunk_section(sec):
                raw_pairs.append((sec, cls_meta, chunk_text))

        total_chunks = len(raw_pairs)
        if total_chunks == 0:
            raise ValueError(f"Zero valid chunks generated for '{norm_doc.source_name}'.")

        enriched: list[KnowledgeChunk] = []
        for idx, (sec, cls_meta, chunk_text) in enumerate(raw_pairs):
            chunk_hash = _sha256_text(chunk_text)[:10]
            chunk_id = f"{cls_meta['knowledge_id']}::v{cls_meta['version']}::c{idx}::{chunk_hash}"
            searchable = f"{norm_doc.source_name}\n{sec.section_path}\n{chunk_text}"
            provenance = ChunkProvenance(
                knowledge_id=cls_meta["knowledge_id"],
                source_id=source_id,
                knowledge_type=cls_meta["knowledge_type"],
                domain=cls_meta["domain"],
                category=cls_meta["category"],
                source=cls_meta["source"],
                source_url=cls_meta["source_url"],
                version=cls_meta["version"],
                reliability_level=cls_meta["reliability_level"],
                verification_status=cls_meta["verification_status"],
                created_at=cls_meta["created_at"],
                updated_at=cls_meta["updated_at"],
                source_tier=cls_meta["source_tier"],
                origin_category=cls_meta["origin_category"],
                chunk_id=chunk_id,
                section_path=sec.section_path,
                content_hash=norm_doc.content_hash,
                file_format=norm_doc.file_format,
                language=cls_meta["language"],
                channel=_detect_primary_tag(searchable, CHANNEL_KEYWORDS),
                product_line=_detect_primary_tag(searchable, PRODUCT_LINE_KEYWORDS),
                tone_of_voice=_detect_primary_tag(searchable, TONE_OF_VOICE_KEYWORDS),
                chunk_index=idx,
                total_chunks=total_chunks,
            )
            enriched.append(KnowledgeChunk(chunk_id=chunk_id, text=chunk_text, provenance=provenance))
        return enriched

    def ingest_file(
        self,
        source_path: str | Path,
        *,
        metadata: SourceMetadataInput | None = None,
        allow_reindex: bool = False,
    ) -> IngestionRecord:
        path = Path(source_path)
        source_id = self.compute_source_id(path)
        file_format = path.suffix.lower().lstrip(".") or "unknown"
        stage = "extraction"

        try:
            raw_doc = self.extract(path)
            stage = "normalization"
            norm_doc = self.normalize(raw_doc)

            stage = "validation"
            if not allow_reindex and self.indexer.has_content_hash(norm_doc.content_hash, norm_doc.normalized_hash):
                record = IngestionRecord(
                    source_id=source_id,
                    source_path=str(path),
                    file_format=norm_doc.file_format,
                    status=IngestionStatus.SKIPPED_DUPLICATE,
                    content_hash=norm_doc.content_hash,
                    normalized_hash=norm_doc.normalized_hash,
                    warnings=norm_doc.parser_warnings,
                )
                self.indexer.record_ingestion(record)
                return record

            stage = "classification"
            classifications = self.classify(norm_doc, metadata=metadata)

            stage = "chunking_and_enrichment"
            chunks = self.chunk_and_enrich(norm_doc, classifications, source_id=source_id)

            stage = "indexing"
            self.indexer.upsert_chunks(chunks)
            record = IngestionRecord(
                source_id=source_id,
                source_path=str(path),
                file_format=norm_doc.file_format,
                status=IngestionStatus.SUCCESS,
                content_hash=norm_doc.content_hash,
                normalized_hash=norm_doc.normalized_hash,
                chunk_count=len(chunks),
                chunk_ids=[c.chunk_id for c in chunks],
                chunks=chunks,
                warnings=norm_doc.parser_warnings,
            )
            self.indexer.record_ingestion(record)
            return record

        except ParserError as exc:
            logger.warning("Ingestion failed at %s for '%s': %s", stage, path.name, exc)
            record = IngestionRecord(
                source_id=source_id,
                source_path=str(path),
                file_format=file_format,
                status=IngestionStatus.FAILED,
                stage_failed=stage,
                error_message=str(exc),
            )
            self.indexer.record_ingestion(record)
            return record
        except Exception as exc:
            logger.warning("Ingestion error at %s for '%s': %s", stage, path.name, exc)
            record = IngestionRecord(
                source_id=source_id,
                source_path=str(path),
                file_format=file_format,
                status=IngestionStatus.FAILED,
                stage_failed=stage,
                error_message=str(exc),
            )
            self.indexer.record_ingestion(record)
            return record

    def ingest_directory(
        self,
        dir_path: str | Path,
        *,
        recursive: bool = False,
        metadata_by_file: dict[str, SourceMetadataInput] | None = None,
        allow_reindex: bool = False,
    ) -> IndexResult:
        root = Path(dir_path)
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError(f"Ingestion directory not found: '{root}'")

        supported = set(self.parser_registry.supported_formats())
        iterator = root.rglob("*") if recursive else root.glob("*")
        files = sorted(p for p in iterator if p.is_file() and p.suffix.lower() in supported)

        records: list[IngestionRecord] = []
        for file_path in files:
            meta = metadata_by_file.get(file_path.name) if metadata_by_file else None
            records.append(self.ingest_file(file_path, metadata=meta, allow_reindex=allow_reindex))

        return IndexResult(
            indexed_count=sum(1 for r in records if r.status == IngestionStatus.SUCCESS),
            skipped_count=sum(1 for r in records if r.status == IngestionStatus.SKIPPED_DUPLICATE),
            quarantined_count=sum(1 for r in records if r.status == IngestionStatus.QUARANTINED),
            failed_count=sum(1 for r in records if r.status == IngestionStatus.FAILED),
            collection_name=self.indexer.collection_name,
            index_mode=self.indexer.index_mode,
            records=records,
        )
