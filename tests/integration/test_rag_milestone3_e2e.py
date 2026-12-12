from __future__ import annotations

from src.core.knowledge.taxonomy import KnowledgeType
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.rag import (
    AbstentionStatus,
    KnowledgeIngestionPipeline,
    KnowledgeRAGService,
    LifecycleStatus,
    RetrievalRequest,
)
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _build_m3_service(tmp_path) -> KnowledgeRAGService:
    return KnowledgeRAGService(
        lifecycle_db_path=tmp_path / "lifecycle.db",
        chroma_db_path=tmp_path / "chromadb",
        bm25_index_path=tmp_path / "chromadb" / "bm25_index_v2.json",
        collection_name="marketing_knowledge_v2",
        embedding_fn=SimpleHashEmbeddingFunction(),
    )


def test_m3_end_to_end_lifecycle_sync_grounded_citations_and_abstention(tmp_path):
    svc = _build_m3_service(tmp_path)
    doc = tmp_path / "tiktok_playbook.md"
    doc.write_text(
        "# TikTok Playbook\n"
        "Best practice playbook for Di Dong Viet: highlight AI camera and trade-in offers on TikTok for Galaxy S26.",
        encoding="utf-8",
    )

    rec = KnowledgeIngestionPipeline().ingest_file(doc)
    svc.create_source(
        source_id=rec.source_id,
        knowledge_id="bp.tiktok_s26",
        title="TikTok S26 Playbook",
        knowledge_type="BEST_PRACTICE",
        domain="content_marketing",
        category="playbook",
        source_ref="tiktok_playbook.md",
        chunks=rec.chunks,
        actor="editor_1",
    )

    # Draft is NOT published -> query_grounded must abstain
    draft_ans = svc.query_grounded(
        RetrievalRequest(query="TikTok AI camera Galaxy S26", knowledge_types=[KnowledgeType.BEST_PRACTICE]),
        rag_v2_enabled=True,
    )
    assert draft_ans.abstention.status == AbstentionStatus.INSUFFICIENT_EVIDENCE
    assert draft_ans.abstention.can_answer is False

    # Verify & publish -> synced to Dense + BM25 -> grounded citations returned
    svc.submit_for_review(rec.source_id, actor="editor_1")
    svc.verify_source(rec.source_id, actor="reviewer_1", reason="Approved")
    pub = svc.publish_source(rec.source_id, actor="publisher_1")
    assert pub.lifecycle_status == LifecycleStatus.PUBLISHED
    assert svc.detect_drift().is_drifted is False

    ok_ans = svc.query_grounded(
        RetrievalRequest(query="TikTok AI camera Galaxy S26", knowledge_types=[KnowledgeType.BEST_PRACTICE]),
        claims=["TikTok playbook highlights AI camera and trade-in offers for Galaxy S26."],
        rag_v2_enabled=True,
    )
    assert ok_ans.abstention.status == AbstentionStatus.SUFFICIENT_EVIDENCE
    assert ok_ans.abstention.can_answer is True
    assert len(ok_ans.citations) == 1
    assert ok_ans.invalid_citations == []
    assert ok_ans.claims[0].supported is True

    # Unsupported metric abstains deterministically
    unsup_ans = svc.query_grounded(
        RetrievalRequest(query="What is AOV and CTR?"),
        rag_v2_enabled=True,
    )
    assert unsup_ans.abstention.status == AbstentionStatus.UNSUPPORTED_BY_DATA
    assert unsup_ans.abstention.can_answer is False

    # Deprecate -> removed from indexes and blocked from retrieval
    svc.deprecate_source(rec.source_id, actor="admin", reason="Campaign ended")
    after_dep = svc.query_grounded(
        RetrievalRequest(query="TikTok AI camera Galaxy S26", knowledge_types=[KnowledgeType.BEST_PRACTICE]),
        rag_v2_enabled=True,
    )
    assert after_dep.citations == []
    assert after_dep.abstention.can_answer is False


def test_rag_v1_unchanged_when_rag_v2_disabled(tmp_path, monkeypatch):
    # Default config keeps rag_v2_enabled == False
    assert KnowledgeRAGService.is_rag_v2_enabled() is False

    svc = _build_m3_service(tmp_path)
    disabled_ans = svc.query_grounded(RetrievalRequest(query="TikTok"))
    assert disabled_ans.abstention.can_answer is False
    assert "RAG_V2_DISABLED" in disabled_ans.abstention.reason_codes

    # Legacy CorePipelineService + BrandKnowledgeDB continues working identically
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    content_dir = tmp_path / "content"
    content_dir.mkdir()
    (content_dir / "guide.txt").write_text("Di Dong Viet TikTok brand guideline.", encoding="utf-8")
    init_db(str(db_path))
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")

    kb = BrandKnowledgeDB(db_path=str(tmp_path / "chroma_v1"), content_dir=str(content_dir), embedding_fn=SimpleHashEmbeddingFunction())
    kb.ensure_brand_knowledge_fresh()
    pipeline = CorePipelineService(
        repository=DatabaseTool(db_path=db_path, processed_dir=processed_dir),
        knowledge_db=kb,
        memory_db_path=tmp_path / "memory.db",
    )
    res = pipeline.run_pipeline_sync(run_id="m3v1ok", user_query="list top revenue")
    assert res["status"] == "COMPLETED"


def test_def08_per_claim_evidence_selection_and_full_chain_failure_recovery(tmp_path):
    svc = _build_m3_service(tmp_path)

    svc.create_source(
        source_id="src_cam",
        knowledge_id="bp.camera",
        title="Camera Playbook",
        knowledge_type="BEST_PRACTICE",
        domain="content_marketing",
        category="playbook",
        source_ref="cam.md",
        chunks=[
            {"chunk_id": "c_cam", "text": "TikTok Galaxy S26 campaign focuses on AI camera.", "metadata": {"source": "Camera Playbook"}},
        ],
        actor="editor",
    )
    svc.submit_for_review("src_cam", actor="editor")
    svc.verify_source("src_cam", actor="reviewer", reason="ok")
    svc.publish_source("src_cam", actor="publisher")

    svc.create_source(
        source_id="src_trade",
        knowledge_id="bp.tradein",
        title="Trade-in Playbook",
        knowledge_type="BEST_PRACTICE",
        domain="content_marketing",
        category="playbook",
        source_ref="trade.md",
        chunks=[
            {"chunk_id": "c_trade", "text": "Trade-in bonus offers 30% discount on Galaxy S26.", "metadata": {"source": "Trade-in Playbook"}},
        ],
        actor="editor",
    )
    svc.submit_for_review("src_trade", actor="editor")
    svc.verify_source("src_trade", actor="reviewer", reason="ok")
    svc.publish_source("src_trade", actor="publisher")

    # Multi-claim + 1 unsupported claim -> each claim gets ONLY its own matching citation(s)
    ans = svc.query_grounded(
        RetrievalRequest(query="TikTok Galaxy S26 AI camera trade-in bonus", knowledge_types=[KnowledgeType.BEST_PRACTICE], top_k=5),
        claims=[
            "TikTok Galaxy S26 campaign focuses on AI camera.",
            "Trade-in bonus offers 30% discount on Galaxy S26.",
            "Hanoi weather forecast is sunny tomorrow.",
        ],
        rag_v2_enabled=True,
    )
    assert ans.abstention.status == AbstentionStatus.PARTIAL_EVIDENCE
    assert ans.abstention.can_answer is True
    assert len(ans.claims) == 3
    assert ans.claims[0].supported is True and len(ans.claims[0].citation_ids) == 1
    assert ans.claims[1].supported is True and len(ans.claims[1].citation_ids) == 1
    assert ans.claims[0].citation_ids != ans.claims[1].citation_ids
    assert ans.claims[2].supported is False and ans.claims[2].citation_ids == []

    # claims=None with multi-chunk evidence does NOT collapse to supporting_evidence[0]
    ans_auto = svc.query_grounded(
        RetrievalRequest(query="TikTok Galaxy S26 AI camera trade-in bonus", knowledge_types=[KnowledgeType.BEST_PRACTICE], top_k=5),
        rag_v2_enabled=True,
    )
    assert ans_auto.abstention.status == AbstentionStatus.SUFFICIENT_EVIDENCE
    assert len(ans_auto.claims) >= 2
    assert "AI camera" in ans_auto.answer and "Trade-in bonus" in ans_auto.answer

    # Full chain failure injection (BM25 write fails) & recovery (reconcile -> rebuild_all)
    orig_save = svc.synchronizer._save_bm25

    def fail_bm25(_bm25):
        raise OSError("Simulated disk full")

    svc.synchronizer._save_bm25 = fail_bm25
    svc.update_source(
        "src_cam",
        chunks=[{"chunk_id": "c_cam_v2", "text": "TikTok Galaxy S26 campaign focuses on AI camera v2.", "metadata": {"source": "Camera Playbook"}}],
        actor="editor",
        reason="v2",
    )
    # While v1.1.0 is DRAFT, v1.0.0 c_cam MUST remain authorized
    draft_ans = svc.query_grounded(
        RetrievalRequest(query="TikTok Galaxy S26 AI camera", knowledge_types=[KnowledgeType.BEST_PRACTICE], top_k=5),
        claims=["TikTok Galaxy S26 campaign focuses on AI camera."],
        rag_v2_enabled=True,
    )
    assert draft_ans.abstention.can_answer is True

    svc.submit_for_review("src_cam", actor="editor")
    svc.verify_source("src_cam", actor="reviewer", reason="ok v2")
    svc.publish_source("src_cam", actor="publisher")
    assert svc.detect_drift().is_drifted is True

    # Recover BM25 and reconcile
    svc.synchronizer._save_bm25 = orig_save
    rec_report = svc.reconcile_indexes()
    assert rec_report.overall_status.value == "SYNCED"
    assert rec_report.drift_after.is_drifted is False
    reb_report = svc.rebuild_indexes()
    assert reb_report.overall_status.value == "SYNCED"
    assert reb_report.drift_after.is_drifted is False


def test_aud2_end_to_end_temporal_grounding_derivative_and_roas_integration(tmp_path):
    svc = _build_m3_service(tmp_path)

    # 1. JSON secret in reason is redacted before SQLite persistence
    svc.create_source(
        source_id="src_undated",
        knowledge_id="bp.rev",
        title="Revenue Report",
        knowledge_type="BEST_PRACTICE",
        domain="marketing_analytics_measurement",
        category="analytics",
        source_ref="rev.md",
        chunks=[{"chunk_id": "c_rev", "text": "Revenue increased by 20% for Galaxy S26.", "metadata": {"source": "Revenue Report"}}],
        actor="editor",
        reason='{"password":"e2e_secret_password","note":"initial import"}',
    )
    audit_logs = svc.get_audit_logs("src_undated")
    assert all("e2e_secret_password" not in log.reason for log in audit_logs)

    svc.submit_for_review("src_undated", actor="editor")
    svc.verify_source("src_undated", actor="reviewer", reason="ok")
    svc.publish_source("src_undated", actor="publisher")

    # 2. Temporal claim ("In Q1 2026...") against undated evidence abstains as INSUFFICIENT_EVIDENCE
    ans_temp = svc.query_grounded(
        RetrievalRequest(query="Revenue increased Galaxy S26", knowledge_types=[KnowledgeType.BEST_PRACTICE], top_k=5),
        claims=["In Q1 2026, revenue increased by 20% for Galaxy S26."],
        rag_v2_enabled=True,
    )
    assert ans_temp.claims[0].supported is False
    assert ans_temp.claims[0].temporal_grounding_status == "missing_temporal_evidence"
    assert ans_temp.abstention.status == AbstentionStatus.INSUFFICIENT_EVIDENCE

    # 3. ROAS calculation query without attribution/actual spend abstains as UNSUPPORTED_BY_DATA
    ans_roas = svc.query_grounded(
        RetrievalRequest(query="Calculate ROAS for Galaxy S26"),
        rag_v2_enabled=True,
    )
    assert ans_roas.abstention.status == AbstentionStatus.UNSUPPORTED_BY_DATA
    assert ans_roas.abstention.can_answer is False
