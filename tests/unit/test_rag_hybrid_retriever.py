from __future__ import annotations

import chromadb
import pytest

from src.rag.bm25 import BM25OkapiIndex
from src.rag.dense_retriever import DenseChromaRetriever
from src.rag.hybrid_retriever import HybridKnowledgeRetriever
from src.rag.schemas import BackendStatus, RetrievalConfiguration, RetrievalRequest
from src.vector_db import SimpleHashEmbeddingFunction


def _setup_hybrid_stores(tmp_path):
    docs = [
        {
            "chunk_id": "c_s1_1",
            "text": "TikTok creator playbook for Galaxy S26 AI camera launch.",
            "metadata": {
                "knowledge_id": "k1",
                "source_id": "src_1",
                "chunk_id": "c_s1_1",
                "content_hash": "hash_1",
                "knowledge_type": "BEST_PRACTICE",
                "domain": "advertising_promotion",
                "category": "playbook",
                "verification_status": "verified",
                "reliability_level": "INTERNAL_OPERATIONAL",
                "source_tier": "INTERNAL_PROJECT_DATA",
                "origin_category": "INTERNAL_SYNTHETIC_DATASET",
            },
        },
        {
            "chunk_id": "c_s1_2",
            "text": "TikTok hook structure: 3-second problem framing and trade-in CTA.",
            "metadata": {
                "knowledge_id": "k1",
                "source_id": "src_1",
                "chunk_id": "c_s1_2",
                "content_hash": "hash_2",
                "knowledge_type": "BEST_PRACTICE",
                "domain": "advertising_promotion",
                "category": "playbook",
                "verification_status": "verified",
                "reliability_level": "INTERNAL_OPERATIONAL",
                "source_tier": "INTERNAL_PROJECT_DATA",
                "origin_category": "INTERNAL_SYNTHETIC_DATASET",
            },
        },
        {
            "chunk_id": "c_s1_3",
            "text": "TikTok video pacing and lighting checklist for creators.",
            "metadata": {
                "knowledge_id": "k1",
                "source_id": "src_1",
                "chunk_id": "c_s1_3",
                "content_hash": "hash_3",
                "knowledge_type": "BEST_PRACTICE",
                "domain": "advertising_promotion",
                "category": "playbook",
                "verification_status": "verified",
                "reliability_level": "INTERNAL_OPERATIONAL",
                "source_tier": "INTERNAL_PROJECT_DATA",
                "origin_category": "INTERNAL_SYNTHETIC_DATASET",
            },
        },
        {
            "chunk_id": "c_unv_4",
            "text": "TikTok unverified draft claiming 999% CTR boost.",
            "metadata": {
                "knowledge_id": "k_bad",
                "source_id": "src_bad",
                "chunk_id": "c_unv_4",
                "content_hash": "hash_4",
                "knowledge_type": "BEST_PRACTICE",
                "domain": "advertising_promotion",
                "category": "draft",
                "verification_status": "unverified",
                "reliability_level": "LLM_GENERATED_UNVERIFIED",
                "source_tier": "LLM_GENERATED",
                "origin_category": "UNVERIFIED_OR_LLM_GENERATED",
            },
        },
    ]
    chroma_dir = tmp_path / "chromadb"
    client = chromadb.PersistentClient(path=str(chroma_dir))
    col = client.get_or_create_collection("marketing_knowledge_v2", embedding_function=SimpleHashEmbeddingFunction())
    col.upsert(
        ids=[d["chunk_id"] for d in docs],
        documents=[d["text"] for d in docs],
        metadatas=[d["metadata"] for d in docs],
    )
    dense = DenseChromaRetriever(db_path=chroma_dir, collection_name="marketing_knowledge_v2")
    bm25 = BM25OkapiIndex().build(docs)
    return dense, bm25


def test_hybrid_rrf_fusion_source_cap_and_verification_gating(tmp_path):
    dense, bm25 = _setup_hybrid_stores(tmp_path)
    retriever = HybridKnowledgeRetriever(
        dense_retriever=dense,
        bm25_index=bm25,
        config=RetrievalConfiguration(max_chunks_per_source=2, final_top_k=5),
    )

    resp = retriever.retrieve(RetrievalRequest(query="TikTok creator Galaxy S26"))
    assert resp.degraded is False
    assert resp.error is None
    # Max 2 chunks from src_1, and unverified c_unv_4 is excluded from verified results
    assert len(resp.results) == 2
    assert all(hit.chunk_id != "c_unv_4" for hit in resp.results)
    assert resp.retrieval_trace.source_capped_count == 1
    assert resp.results[0].rrf_score is not None and resp.results[0].rrf_score > 0
    assert resp.results[0].dense_rank is not None
    assert resp.results[0].bm25_rank is not None

    # Admin view keeps unverified separate
    resp_adm = retriever.retrieve(RetrievalRequest(query="TikTok CTR", include_unverified_admin=True))
    assert all(hit.chunk_id != "c_unv_4" for hit in resp_adm.results)
    assert any(hit.chunk_id == "c_unv_4" and hit.is_verified_evidence is False for hit in resp_adm.unverified_admin_results)


def test_hybrid_partial_and_dual_backend_failure_handling(tmp_path):
    _, bm25 = _setup_hybrid_stores(tmp_path)
    missing_dense = DenseChromaRetriever(db_path=tmp_path / "missing", collection_name="marketing_knowledge_v2")

    partial_ret = HybridKnowledgeRetriever(dense_retriever=missing_dense, bm25_index=bm25)
    resp = partial_ret.retrieve(RetrievalRequest(query="TikTok creator"))
    assert resp.degraded is True
    assert resp.error is None
    assert len(resp.results) > 0
    assert resp.results[0].retrieval_method == "bm25_only_degraded"
    assert resp.backend_status["dense"].status == "unavailable"
    assert resp.backend_status["bm25"].status == "ok"

    dual_fail = HybridKnowledgeRetriever(dense_retriever=missing_dense, bm25_index=None)
    resp_fail = dual_fail.retrieve(RetrievalRequest(query="TikTok creator"))
    assert resp_fail.degraded is True
    assert resp_fail.error is not None
    assert resp_fail.results == []
    assert resp_fail.backend_status["dense"].status == "unavailable"
    assert resp_fail.backend_status["dense"].error
    assert resp_fail.backend_status["bm25"].status == "unavailable"
