from __future__ import annotations

from src.core.knowledge import KnowledgeType
from src.rag.bm25 import BM25OkapiIndex
from src.rag.dense_retriever import DenseChromaRetriever
from src.rag.domain_router import SpecializedKnowledgeRouter
from src.rag.hybrid_retriever import HybridKnowledgeRetriever
from src.rag.processing import KnowledgeIngestionPipeline, StagedChromaIndexer
from src.rag.schemas import IngestionStatus, RetrievalRequest
from src.vector_db import SimpleHashEmbeddingFunction


def test_m1_chunks_to_bm25_and_chroma_to_hybrid_and_specialized_router(tmp_path):
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    chroma_dir = tmp_path / "chromadb"
    bm25_path = tmp_path / "bm25_index_v2.json"

    (source_dir / "tiktok_playbook.md").write_text(
        "# TikTok Creator Playbook\n"
        "Best practice playbook: Chiến lược định vị thương hiệu smartphone cao cấp trên TikTok.\n\n"
        "## Best Practices\n"
        "Highlight AI camera and trade-in offers in the first 3 seconds.",
        encoding="utf-8",
    )
    (source_dir / "campaign_notes.txt").write_text(
        "Case study Galaxy S26 campaign achieved strong conversion-to-reach efficiency on TikTok.",
        encoding="utf-8",
    )

    indexer = StagedChromaIndexer(
        db_path=chroma_dir,
        collection_name="marketing_knowledge_v2",
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    pipeline = KnowledgeIngestionPipeline(indexer=indexer)
    ingest_res = pipeline.ingest_directory(source_dir)
    assert ingest_res.indexed_count == 2
    assert ingest_res.failed_count == 0

    all_chunks = [chunk for rec in ingest_res.records if rec.status == IngestionStatus.SUCCESS for chunk in rec.chunks]
    bm25 = BM25OkapiIndex().build(all_chunks)
    bm25.save(bm25_path)
    loaded_bm25 = BM25OkapiIndex.load(bm25_path)

    dense = DenseChromaRetriever(
        db_path=chroma_dir,
        collection_name="marketing_knowledge_v2",
        embedding_fn=SimpleHashEmbeddingFunction(),
    )
    hybrid = HybridKnowledgeRetriever(dense_retriever=dense, bm25_index=loaded_bm25)
    router = SpecializedKnowledgeRouter(hybrid_retriever=hybrid)

    # Accent-insensitive Vietnamese query through Hybrid + Specialized Router
    resp_vi = router.retrieve(
        RetrievalRequest(
            query="chien luoc dinh vi thuong hieu TikTok",
            knowledge_types=[KnowledgeType.BEST_PRACTICE],
        )
    )
    assert resp_vi.degraded is False
    assert resp_vi.total_results >= 1
    top_hit = resp_vi.results[0]
    assert top_hit.rrf_score is not None
    assert top_hit.metadata["source_id"]
    assert top_hit.metadata["knowledge_id"]
    assert resp_vi.retrieval_trace.execution_duration_ms >= 0.0

    # Deterministic formula query never falls back to vector prose
    resp_formula = router.retrieve(RetrievalRequest(query="formula ASP", knowledge_types=[KnowledgeType.FORMULA]))
    assert resp_formula.deterministic_tool_hint["tool"] == "evaluate_formula"
    assert resp_formula.results[0].retrieval_method == "registry_formula"
