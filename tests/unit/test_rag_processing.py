from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    ReliabilityLevel,
    VerificationStatus,
)
from src.rag.processing import InMemoryStagingIndexer, KnowledgeIngestionPipeline
from src.rag.schemas import IngestionStatus, SourceMetadataInput

MANDATORY_12_PROVENANCE_FIELDS = {
    "knowledge_id",
    "source_id",
    "knowledge_type",
    "domain",
    "category",
    "source",
    "source_url",
    "version",
    "reliability_level",
    "verification_status",
    "created_at",
    "updated_at",
}


def test_processing_pipeline_preserves_12_provenance_fields_and_deterministic_ids(tmp_path):
    md_file = tmp_path / "tiktok_guide.md"
    md_file.write_text(
        "# TikTok Playbook\n"
        "Use creator tone-of-voice for Galaxy S26 camera demonstrations.\n\n"
        "## Conversion Rules\n"
        "Always include trade-in CTA.",
        encoding="utf-8",
    )

    indexer = InMemoryStagingIndexer()
    pipeline = KnowledgeIngestionPipeline(indexer=indexer)
    rec1 = pipeline.ingest_file(md_file)

    assert rec1.status == IngestionStatus.SUCCESS
    assert rec1.chunk_count >= 2
    for chunk in rec1.chunks:
        chroma_meta = chunk.provenance.to_chroma_metadata()
        assert MANDATORY_12_PROVENANCE_FIELDS.issubset(chroma_meta.keys())
        assert chroma_meta["verification_status"] == VerificationStatus.PENDING_REVIEW.value
        assert chroma_meta["channel"] == "TikTok"
        assert chroma_meta["section_path"].startswith("TikTok Playbook")

    # Duplicate detection skips identical content when allow_reindex=False
    rec_dup = pipeline.ingest_file(md_file, allow_reindex=False)
    assert rec_dup.status == IngestionStatus.SKIPPED_DUPLICATE
    assert indexer.count() == rec1.chunk_count

    # Re-indexing with allow_reindex=True produces exact same deterministic chunk IDs
    rec_reindex = pipeline.ingest_file(md_file, allow_reindex=True)
    assert rec_reindex.status == IngestionStatus.SUCCESS
    assert rec_reindex.chunk_ids == rec1.chunk_ids
    assert indexer.count() == rec1.chunk_count


def test_processing_quarantine_and_failure_recording(tmp_path):
    with pytest.raises(ValidationError, match="LLM-generated"):
        SourceMetadataInput(
            source_tier=KnowledgeSourceTier.LLM_GENERATED,
            origin_category=KnowledgeOriginCategory.UNVERIFIED_OR_LLM_GENERATED,
            reliability_level=ReliabilityLevel.VERIFIED_AUTHORITATIVE,
            verification_status=VerificationStatus.VERIFIED,
        )

    bad_xlsx = tmp_path / "corrupt.xlsx"
    bad_xlsx.write_bytes(b"not-a-valid-zip-xlsx")

    indexer = InMemoryStagingIndexer()
    pipeline = KnowledgeIngestionPipeline(indexer=indexer)
    rec = pipeline.ingest_file(bad_xlsx)

    assert rec.status == IngestionStatus.FAILED
    assert rec.stage_failed == "extraction"
    assert rec.error_message
    assert len(indexer.records) == 1
    assert indexer.records[0].status == IngestionStatus.FAILED


def test_yaml_items_keep_atomic_chunks_and_exact_metadata(tmp_path):
    yaml_file = tmp_path / "formulas.yaml"
    yaml_file.write_text(
        """
items:
  - knowledge_id: formula.test_asp
    name: ASP Formula
    knowledge_type: FORMULA
    domain: pricing_strategy
    category: pricing_and_unit_economics
    description: Average realized price per unit sold.
    definition: Total revenue divided by total units sold.
    source: Retail Analytics Standard
    author_or_organization: Domain Layer
    reliability_level: VERIFIED_AUTHORITATIVE
    source_tier: ACADEMIC_EDUCATIONAL
    origin_category: FORMULA_DEFINITION
    verification_status: verified
    expression: revenue / units_sold
    required_variables: [revenue, units_sold]
    units: VND per unit
    calculation_grain: portfolio_or_sku
    denominator_rules: Return None if units_sold <= 0
    missing_data_behavior: Return UNSUPPORTED
    attribution_requirements: None
""",
        encoding="utf-8",
    )

    pipeline = KnowledgeIngestionPipeline()
    rec = pipeline.ingest_file(yaml_file)
    assert rec.status == IngestionStatus.SUCCESS
    assert rec.chunk_count == 1
    meta = rec.chunks[0].provenance
    assert meta.knowledge_id == "formula.test_asp"
    assert meta.knowledge_type == KnowledgeType.FORMULA
    assert meta.verification_status == VerificationStatus.VERIFIED
