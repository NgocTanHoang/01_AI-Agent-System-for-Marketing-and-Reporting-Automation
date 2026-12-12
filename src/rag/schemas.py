from __future__ import annotations

import math
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
    VerificationStatus,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _enforce_quarantine_rules(
    *,
    source_tier: KnowledgeSourceTier,
    origin_category: KnowledgeOriginCategory,
    reliability_level: ReliabilityLevel,
    verification_status: VerificationStatus,
) -> None:
    if (
        source_tier == KnowledgeSourceTier.LLM_GENERATED
        or origin_category == KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED
    ):
        if verification_status == VerificationStatus.VERIFIED:
            raise ValueError("LLM-generated or unverified content cannot be marked as verified.")
        if reliability_level in {
            ReliabilityLevel.VERIFIED_AUTHORITATIVE,
            ReliabilityLevel.PEER_REVIEWED_OR_ESTABLISHED,
        }:
            raise ValueError("LLM-generated or unverified content cannot have authoritative reliability.")

    if (
        origin_category == KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET
        and reliability_level == ReliabilityLevel.VERIFIED_AUTHORITATIVE
    ):
        raise ValueError("Synthetic project dataset items cannot be labeled VERIFIED_AUTHORITATIVE.")


class IngestionStatus(str, Enum):
    SUCCESS = "SUCCESS"
    SKIPPED_DUPLICATE = "SKIPPED_DUPLICATE"
    QUARANTINED = "QUARANTINED"
    FAILED = "FAILED"


class SourceMetadataInput(BaseModel):
    """Optional caller-supplied provenance overrides validated against quarantine rules."""

    knowledge_id: str | None = None
    knowledge_type: KnowledgeType | None = None
    domain: MarketingDomain | None = None
    category: str | None = None
    source: str | None = None
    source_url: str | None = None
    version: str = "1.0.0"
    reliability_level: ReliabilityLevel | None = None
    source_tier: KnowledgeSourceTier | None = None
    origin_category: KnowledgeOriginCategory | None = None
    verification_status: VerificationStatus | None = None
    language: str | None = None
    created_at: str | None = None
    updated_at: str | None = None

    @model_validator(mode="after")
    def _validate_quarantine(self) -> "SourceMetadataInput":
        if (
            self.source_tier is not None
            and self.origin_category is not None
            and self.reliability_level is not None
            and self.verification_status is not None
        ):
            _enforce_quarantine_rules(
                source_tier=self.source_tier,
                origin_category=self.origin_category,
                reliability_level=self.reliability_level,
                verification_status=self.verification_status,
            )
        elif (
            self.source_tier == KnowledgeSourceTier.LLM_GENERATED
            or self.origin_category == KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED
        ):
            if self.verification_status == VerificationStatus.VERIFIED:
                raise ValueError("LLM-generated or unverified content cannot be marked as verified.")
            if self.reliability_level in {
                ReliabilityLevel.VERIFIED_AUTHORITATIVE,
                ReliabilityLevel.PEER_REVIEWED_OR_ESTABLISHED,
            }:
                raise ValueError("LLM-generated or unverified content cannot have authoritative reliability.")
        return self


class ParsedSection(BaseModel):
    """Structured extraction unit emitted by format-specific parsers."""

    section_path: str = Field(..., min_length=1)
    heading: str = ""
    content: str = Field(..., min_length=1)
    kind: Literal[
        "prose",
        "markdown_section",
        "csv_table",
        "xlsx_sheet",
        "docx_paragraph",
        "docx_table",
        "yaml_knowledge_item",
    ]
    row_start: int | None = None
    row_end: int | None = None
    sheet_name: str | None = None
    headers: list[str] = Field(default_factory=list)
    structured_item: dict[str, Any] | None = None


class RawDocument(BaseModel):
    """Output of Stage 1 (Extraction)."""

    source_path: str
    source_name: str
    file_format: str
    content_hash: str
    file_size_bytes: int
    sections: list[ParsedSection] = Field(default_factory=list)
    raw_text: str = ""
    encoding_used: str = "utf-8"
    parser_warnings: list[str] = Field(default_factory=list)


class NormalizedDocument(BaseModel):
    """Output of Stage 2 (Normalization)."""

    source_path: str
    source_name: str
    file_format: str
    content_hash: str
    normalized_hash: str
    sections: list[ParsedSection] = Field(default_factory=list)
    normalized_text: str = ""
    parser_warnings: list[str] = Field(default_factory=list)


class ChunkProvenance(BaseModel):
    """Full 12-field mandatory provenance + retrieval metadata attached to every indexed chunk."""

    # 12 mandatory provenance fields
    knowledge_id: str = Field(..., min_length=2)
    source_id: str = Field(..., min_length=4)
    knowledge_type: KnowledgeType
    domain: MarketingDomain
    category: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    source_url: str | None = None
    version: str = Field(default="1.0.0", min_length=1)
    reliability_level: ReliabilityLevel
    verification_status: VerificationStatus
    created_at: str = Field(..., min_length=4)
    updated_at: str = Field(..., min_length=4)

    # Additional provenance & retrieval metadata
    source_tier: KnowledgeSourceTier
    origin_category: KnowledgeOriginCategory
    chunk_id: str = Field(..., min_length=4)
    section_path: str = Field(..., min_length=1)
    content_hash: str = Field(..., min_length=8)
    file_format: str = Field(..., min_length=1)
    language: str = Field(default="vi", min_length=2)
    channel: str = "general"
    product_line: str = "general"
    tone_of_voice: str = "general"
    chunk_index: int = Field(..., ge=0)
    total_chunks: int = Field(..., ge=1)

    @model_validator(mode="after")
    def _validate_provenance_quarantine(self) -> "ChunkProvenance":
        _enforce_quarantine_rules(
            source_tier=self.source_tier,
            origin_category=self.origin_category,
            reliability_level=self.reliability_level,
            verification_status=self.verification_status,
        )
        return self

    def to_chroma_metadata(self) -> dict[str, str | int | float | bool]:
        """Serialize metadata for ChromaDB (flat primitives only, preserving all 12 provenance keys)."""
        return {
            "knowledge_id": self.knowledge_id,
            "source_id": self.source_id,
            "knowledge_type": self.knowledge_type.value,
            "domain": self.domain.value,
            "category": self.category,
            "source": self.source,
            "source_url": self.source_url or "",
            "version": self.version,
            "reliability_level": self.reliability_level.value,
            "verification_status": self.verification_status.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "source_tier": self.source_tier.value,
            "origin_category": self.origin_category.value,
            "chunk_id": self.chunk_id,
            "section_path": self.section_path,
            "content_hash": self.content_hash,
            "file_format": self.file_format,
            "language": self.language,
            "channel": self.channel,
            "product_line": self.product_line,
            "tone_of_voice": self.tone_of_voice,
            "chunk_index": self.chunk_index,
            "total_chunks": self.total_chunks,
        }


class KnowledgeChunk(BaseModel):
    chunk_id: str
    text: str = Field(..., min_length=1)
    provenance: ChunkProvenance


class IngestionRecord(BaseModel):
    source_id: str
    source_path: str
    file_format: str
    status: IngestionStatus
    stage_failed: str | None = None
    error_message: str | None = None
    content_hash: str | None = None
    normalized_hash: str | None = None
    chunk_count: int = 0
    chunk_ids: list[str] = Field(default_factory=list)
    chunks: list[KnowledgeChunk] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    processed_at: str = Field(default_factory=utc_now_iso)


class IndexResult(BaseModel):
    indexed_count: int = 0
    skipped_count: int = 0
    quarantined_count: int = 0
    failed_count: int = 0
    collection_name: str
    index_mode: str
    records: list[IngestionRecord] = Field(default_factory=list)


RetrievalMode = Literal["hybrid", "dense", "bm25"]


class RetrievalConfiguration(BaseModel):
    """Centralized retrieval configuration validated against invalid weights, NaN/Inf, and non-positive K."""

    retrieval_mode: RetrievalMode = "hybrid"
    dense_top_k: int = Field(default=20, ge=1)
    bm25_top_k: int = Field(default=20, ge=1)
    final_top_k: int = Field(default=5, ge=1)
    rrf_k: int = Field(default=60, ge=1)
    dense_weight: float = Field(default=0.5, ge=0.0)
    bm25_weight: float = Field(default=0.5, ge=0.0)
    max_chunks_per_source: int = Field(default=2, ge=1)
    verification_filters: list[str] = Field(default_factory=lambda: ["verified", "pending_review"])
    verified_only: bool = False
    allow_partial_degradation: bool = True

    @model_validator(mode="after")
    def _validate_weights(self) -> "RetrievalConfiguration":
        for name, val in (("dense_weight", self.dense_weight), ("bm25_weight", self.bm25_weight)):
            if math.isnan(val) or math.isinf(val):
                raise ValueError(f"{name} must be a finite number.")
        if self.dense_weight == 0.0 and self.bm25_weight == 0.0:
            raise ValueError("dense_weight and bm25_weight cannot both be zero.")
        return self

    @classmethod
    def from_settings(cls) -> "RetrievalConfiguration":
        from src.config import load_pipeline_settings

        settings = load_pipeline_settings()
        ret = settings.get("retrieval", {}) if isinstance(settings, dict) else {}
        return cls(
            retrieval_mode=ret.get("retrieval_mode", "hybrid"),
            dense_top_k=ret.get("dense_top_k", 20),
            bm25_top_k=ret.get("bm25_top_k", 20),
            final_top_k=ret.get("final_top_k", 5),
            rrf_k=ret.get("rrf_k", 60),
            dense_weight=ret.get("dense_weight", 0.5),
            bm25_weight=ret.get("bm25_weight", 0.5),
            max_chunks_per_source=ret.get("max_chunks_per_source", 2),
            verification_filters=ret.get("verification_filters", ["verified", "pending_review"]),
            allow_partial_degradation=ret.get("allow_partial_degradation", True),
        )


class RetrievalRequest(BaseModel):
    query: str
    retrieval_mode: RetrievalMode | None = None
    top_k: int | None = Field(default=None, ge=1)
    filters: dict[str, Any] = Field(default_factory=dict)
    knowledge_types: list[KnowledgeType] = Field(default_factory=list)
    domains: list[MarketingDomain] = Field(default_factory=list)
    verified_only: bool = False
    include_unverified_admin: bool = False
    is_simple_lookup: bool = False
    available_data_fields: set[str] | None = None
    benchmark_context: dict[str, str] = Field(default_factory=dict)


class BackendStatus(BaseModel):
    name: str
    status: Literal["ok", "unavailable", "empty", "error", "skipped"]
    candidate_count: int = 0
    latency_ms: float = 0.0
    error: str | None = None


class RetrievalHit(BaseModel):
    document_id: str
    knowledge_id: str | None = None
    source_id: str | None = None
    chunk_id: str
    knowledge_type: str | None = None
    domain: str | None = None
    category: str | None = None
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    dense_rank: int | None = None
    bm25_rank: int | None = None
    dense_distance: float | None = None
    dense_similarity: float | None = None
    bm25_score: float | None = None
    rrf_score: float | None = None
    final_rank: int | None = None
    retrieval_method: str
    verification_status: str | None = None
    reliability_level: str | None = None
    is_verified_evidence: bool = True


class RetrievalTrace(BaseModel):
    query_classification: str = "general"
    selected_knowledge_types: list[str] = Field(default_factory=list)
    selected_domains: list[str] = Field(default_factory=list)
    dense_status: BackendStatus = Field(default_factory=lambda: BackendStatus(name="dense", status="skipped"))
    bm25_status: BackendStatus = Field(default_factory=lambda: BackendStatus(name="bm25", status="skipped"))
    candidate_counts: dict[str, int] = Field(default_factory=dict)
    applied_filters: dict[str, Any] = Field(default_factory=dict)
    deduplicated_count: int = 0
    source_capped_count: int = 0
    fusion_ranks: list[dict[str, Any]] = Field(default_factory=list)
    final_result_ids: list[str] = Field(default_factory=list)
    execution_duration_ms: float = 0.0
    routing_notes: list[str] = Field(default_factory=list)


class RetrievalResponse(BaseModel):
    query: str
    retrieval_mode: RetrievalMode
    results: list[RetrievalHit] = Field(default_factory=list)
    unverified_admin_results: list[RetrievalHit] = Field(default_factory=list)
    total_results: int = 0
    applied_filters: dict[str, Any] = Field(default_factory=dict)
    retrieval_trace: RetrievalTrace = Field(default_factory=RetrievalTrace)
    backend_status: dict[str, BackendStatus] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    degraded: bool = False
    error: str | None = None
    deterministic_tool_hint: dict[str, Any] | None = None
