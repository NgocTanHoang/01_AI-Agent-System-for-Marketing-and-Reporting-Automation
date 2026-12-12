from __future__ import annotations

import json
from pathlib import Path

import docx
import openpyxl
import pytest

from src.config import CONFIG_DIR
from src.rag.processing import KnowledgeIngestionPipeline, StagedChromaIndexer
from src.rag.schemas import IngestionStatus
from src.vector_db import SimpleHashEmbeddingFunction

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


def test_staged_chroma_indexer_protects_legacy_collections(tmp_path):
    with pytest.raises(ValueError, match="protected legacy storage"):
        StagedChromaIndexer(db_path=tmp_path / "chromadb", collection_name="brand_knowledge")
    with pytest.raises(ValueError, match="protected legacy storage"):
        StagedChromaIndexer(db_path=tmp_path / "chromadb", collection_name="good_reports")


def test_end_to_end_multi_format_ingestion_and_recovery(tmp_path):
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    chroma_dir = tmp_path / "chromadb"

    (source_dir / "01_brand.txt").write_text(
        "Di Dong Viet Brand Guideline.\n\nFocus on flagship smartphone trade-in and authentic warranty.",
        encoding="utf-8",
    )
    (source_dir / "02_playbook.md").write_text(
        "# TikTok Playbook\nCreator video hooks.\n\n## KPIs\nTrack conversions and reach.",
        encoding="utf-8",
    )
    (source_dir / "03_campaigns.csv").write_text(
        "campaign,channel,budget\nCamp_A,TikTok,500000000\nCamp_B,Facebook,300000000\n",
        encoding="utf-8",
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Metrics"
    ws.append(["metric", "status"])
    ws.append(["ASP", "SUPPORTED"])
    ws.append(["AOV", "UNSUPPORTED"])
    wb.save(source_dir / "04_metrics.xlsx")
    wb.close()

    doc = docx.Document()
    doc.add_heading("Executive Brief", level=1)
    doc.add_paragraph("Prioritize hero SKU iPhone 16 on TikTok.")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "SKU"
    tbl.cell(0, 1).text = "Action"
    tbl.cell(1, 0).text = "iPhone 16"
    tbl.cell(1, 1).text = "Scale"
    doc.save(source_dir / "05_brief.docx")

    (source_dir / "06_knowledge.yaml").write_text(
        """
items:
  - knowledge_id: rule.test_m1
    name: Test Rule
    knowledge_type: DECISION_RULE
    domain: marketing_analytics_measurement
    category: guardrail
    description: Do not fabricate CTR.
    definition: Mark CTR as UNSUPPORTED.
    source: Internal Policy
    author_or_organization: Analytics
    reliability_level: INTERNAL_OPERATIONAL
    source_tier: INTERNAL_PROJECT_DATA
    origin_category: CONTEXT_DEPENDENT_DECISION_RULE
    verification_status: verified
    condition: CTR requested
    interpretation: clicks absent
    recommended_action: Abstain on CTR
    scope: all
    confidence_requirements: 100%
""",
        encoding="utf-8",
    )

    # Corrupt file to verify explicit failure recording without halting valid files
    (source_dir / "99_corrupt.xlsx").write_bytes(b"corrupt-binary")

    indexer = StagedChromaIndexer(
        db_path=chroma_dir,
        collection_name="marketing_knowledge_v2_test",
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    pipeline = KnowledgeIngestionPipeline(indexer=indexer)

    res1 = pipeline.ingest_directory(source_dir)
    assert res1.indexed_count == 6
    assert res1.failed_count == 1
    assert res1.skipped_count == 0
    assert indexer.count() >= 7

    stored = indexer._collection.get(include=["metadatas", "documents"])
    assert len(stored["ids"]) == indexer.count()
    for meta in stored["metadatas"]:
        assert MANDATORY_12_PROVENANCE_FIELDS.issubset(meta.keys())

    manifest = json.loads(indexer.manifest_path.read_text(encoding="utf-8"))
    failed_records = [r for r in manifest["records"] if r["status"] == IngestionStatus.FAILED.value]
    assert len(failed_records) == 1
    assert failed_records[0]["stage_failed"] == "extraction"

    # Second run skips all 6 valid files as duplicates and does not inflate collection count
    count_before = indexer.count()
    res2 = pipeline.ingest_directory(source_dir, allow_reindex=False)
    assert res2.indexed_count == 0
    assert res2.skipped_count == 6
    assert res2.failed_count == 1
    assert indexer.count() == count_before


def test_real_config_knowledge_yaml_ingests_cleanly_into_isolated_tmp(tmp_path):
    knowledge_dir = Path(CONFIG_DIR) / "knowledge"
    indexer = StagedChromaIndexer(
        db_path=tmp_path / "chromadb_cfg",
        collection_name="marketing_knowledge_cfg_test",
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    pipeline = KnowledgeIngestionPipeline(indexer=indexer)
    res = pipeline.ingest_directory(knowledge_dir)

    assert res.indexed_count == 5
    assert res.failed_count == 1  # benchmarks.yaml intentionally has items: [] (no fabricated benchmarks)
    failed = [r for r in res.records if r.status == IngestionStatus.FAILED]
    assert len(failed) == 1 and "benchmarks.yaml" in failed[0].source_path
    assert indexer.count() >= 15
