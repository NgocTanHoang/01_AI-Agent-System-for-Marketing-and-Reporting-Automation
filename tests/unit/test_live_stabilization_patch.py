from __future__ import annotations

from pathlib import Path

from src.core.knowledge.taxonomy import (
    KnowledgeOriginCategory,
    KnowledgeSourceTier,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
    VerificationStatus,
)
from src.core.llm.routing import resolve_task_chain
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.core.router_agent import MarketingRouterAgent
from src.init_db import init_db
from src.rag.bm25 import BM25OkapiIndex
from src.rag.dense_retriever import DenseChromaRetriever
from src.rag.hybrid_retriever import HybridKnowledgeRetriever
from src.rag.processing import StagedChromaIndexer
from src.rag.schemas import ChunkProvenance, KnowledgeChunk, RetrievalRequest
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def test_llm_provider_chain_resolution_from_env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_CHAIN", "openrouter,openrouter_secondary,cerebras,groq,nvidia")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("CEREBRAS_API_KEY", "cb-key")
    monkeypatch.setenv("GROQ_API_KEY", "gq-key")
    monkeypatch.setenv("NVIDIA_API_KEY", "nv-key")
    monkeypatch.setenv("OPENROUTER_MODEL_PRIMARY", "google/gemma-4-26b-a4b-it:free")
    monkeypatch.setenv("OPENROUTER_MODEL_SECONDARY", "google/gemma-4-31b-it:free")
    monkeypatch.setenv("CEREBRAS_MODEL", "qwen-3.8-27b")
    monkeypatch.setenv("GROQ_MODEL", "qwen/qwen-3.8-27b")
    monkeypatch.setenv("NVIDIA_NIM_MODEL", "qwen/qwen3-27b")

    targets = resolve_task_chain("Data Analyst Agent", task_type="analytical")
    names = [t.provider_name for t in targets]
    assert "openrouter" in names
    assert "cerebras" in names
    assert "groq" in names
    assert "nvidia-nim" in names
    assert targets[0].provider_name == "openrouter"
    assert targets[0].model_id == "google/gemma-4-26b-a4b-it:free"
    assert targets[1].model_id == "google/gemma-4-31b-it:free"


def test_router_routes_s26_strategy_to_hybrid(tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    kb_dir = tmp_path / "chroma"
    content_dir = tmp_path / "mc"
    content_dir.mkdir()
    (content_dir / "s26.md").write_text("# S26 Flagship\n\nChiến lược định vị flagship S26.", encoding="utf-8")
    kb = BrandKnowledgeDB(db_path=str(kb_dir), content_dir=str(content_dir), embedding_fn=SimpleHashEmbeddingFunction())

    from src.tools import EnterpriseDataTools

    router = MarketingRouterAgent(knowledge_db=kb, data_tools=EnterpriseDataTools(db_path=str(db_path)))
    route = router.decide_route("Chiến lược định vị và chiến dịch flagship S26 có điểm gì nổi bật?")
    assert route == "hybrid"


def test_temporal_sql_abstention_for_2028_and_asp_aov_response(tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")
    kb = BrandKnowledgeDB(db_path=str(tmp_path / "chroma"), content_dir=str(tmp_path / "mc"), embedding_fn=SimpleHashEmbeddingFunction())
    svc = CorePipelineService(repository=repo, knowledge_db=kb, memory_db_path=tmp_path / "memory.db")

    # Out-of-range 2028 Q4 -> Temporal Abstention
    res_2028 = svc.run_pipeline_sync(user_query="Doanh thu quý 4 năm 2028 là bao nhiêu?", analysis_mode="fast")
    assert res_2028["status"] == "COMPLETED"
    dash_2028 = svc.get_dashboard_data(run_id=res_2028["run_id"])
    assert dash_2028["abstention"]["can_answer"] is False
    assert "TEMPORAL_OUT_OF_DATA_RANGE" in dash_2028["abstention"]["reason_codes"]
    assert "59," not in res_2028["response_markdown"]
    assert "2028" in res_2028["response_markdown"]

    # Direct ASP/AOV query -> ASP figure + AOV unsupported order_id
    res_asp = svc.run_pipeline_sync(user_query="Tính ASP và AOV của chuỗi trong giai đoạn vừa qua", analysis_mode="fast")
    assert res_asp["status"] == "COMPLETED"
    assert "ASP" in res_asp["response_markdown"]
    assert "order_id" in res_asp["response_markdown"]
    assert "UNSUPPORTED" in res_asp["response_markdown"]


def test_bm25_and_hybrid_exact_identifier_boost_for_goldenflash2026(tmp_path):
    def _prov(kid: str, sid: str, cid: str, src: str, chash: str) -> ChunkProvenance:
        return ChunkProvenance(
            knowledge_id=kid,
            source_id=sid,
            knowledge_type=KnowledgeType.CASE_STUDY,
            domain=MarketingDomain.BRAND_MANAGEMENT,
            category="campaign",
            source=src,
            content_hash=chash,
            reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL,
            verification_status=VerificationStatus.VERIFIED,
            created_at="2026-12-03T00:00:00+00:00",
            updated_at="2026-12-03T00:00:00+00:00",
            source_tier=KnowledgeSourceTier.INTERNAL_PROJECT_DATA,
            origin_category=KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET,
            chunk_id=cid,
            section_path="root",
            file_format="md",
            chunk_index=0,
            total_chunks=1,
        )

    chunks = []
    for i in range(6):
        chunks.append(
            KnowledgeChunk(
                chunk_id=f"s26_old_{i}",
                document_id=f"doc_old_{i}",
                text="Chiến dịch Galaxy S26 Ultra flagship tập trung vào camera AI và ưu đãi đặt trước.",
                provenance=_prov(f"s26.old.{i}", f"src_old_{i}", f"s26_old_{i}", f"old_{i}.txt", f"hash_old_{i}"),
            )
        )
    chunks.append(
        KnowledgeChunk(
            chunk_id="golden_flash_chk",
            document_id="doc_golden",
            text="Chương trình GoldenFlash2026 tặng tai nghe không dây trị giá 1.500.000 VND khi mua Galaxy S26 Ultra.",
            provenance=_prov("promo.goldenflash2026", "src_golden", "golden_flash_chk", "golden_test_promo_2026.md", "hash_golden"),
        )
    )

    bm25 = BM25OkapiIndex().build(chunks)
    indexer = StagedChromaIndexer(
        db_path=tmp_path / "chroma",
        collection_name="test_boost",
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    indexer.upsert_chunks(chunks)
    dense = DenseChromaRetriever(
        db_path=tmp_path / "chroma",
        collection_name="test_boost",
        embedding_fn=SimpleHashEmbeddingFunction(),
    )

    retriever = HybridKnowledgeRetriever(dense_retriever=dense, bm25_index=bm25)
    resp = retriever.retrieve(
        RetrievalRequest(query="Chương trình GoldenFlash2026 có ưu đãi gì cho Galaxy S26 Ultra?", top_k=5)
    )
    assert len(resp.results) >= 1
    assert resp.results[0].source_id == "src_golden"
