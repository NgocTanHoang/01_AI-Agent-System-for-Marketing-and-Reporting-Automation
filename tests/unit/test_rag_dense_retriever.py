from __future__ import annotations

import chromadb
import pytest

from src.rag.dense_retriever import DenseChromaRetriever, _resolve_embedding, select_dense_index
from src.vector_db import SimpleHashEmbeddingFunction


def test_semantic_selection_uses_separate_index_and_missing_cache_uses_hash(monkeypatch):
    settings = {"embedding_backend": "sentence_transformer", "embedding_model": "isolated-model"}
    called = []

    def missing_model(**kwargs):
        called.append(kwargs)
        raise OSError("Local model missing")

    try:
        monkeypatch.setattr(chromadb.utils.embedding_functions, "SentenceTransformerEmbeddingFunction", missing_model)
        fallback, collection, backend = select_dense_index(settings, "marketing_knowledge_v2")
        assert called == [{"model_name": "isolated-model", "local_files_only": True}]
        assert (collection, backend) == ("marketing_knowledge_v2", "hash")
        assert fallback.get_config() == {"dimensions": 128}

        monkeypatch.setattr(
            chromadb.utils.embedding_functions, "SentenceTransformerEmbeddingFunction",
            lambda **kwargs: SimpleHashEmbeddingFunction(dimensions=256),
        )
        _resolve_embedding.cache_clear()
        semantic, collection, backend = select_dense_index(settings, "marketing_knowledge_v2")
        assert backend == "sentence_transformer"
        assert collection.startswith("marketing_knowledge_v2_st_")
        assert semantic.get_config() == {"dimensions": 256}
    finally:
        _resolve_embedding.cache_clear()


def test_dense_retriever_protects_legacy_and_handles_missing_or_empty_collection(tmp_path):
    with pytest.raises(ValueError, match="protected legacy"):
        DenseChromaRetriever(db_path=tmp_path, collection_name="brand_knowledge")

    missing = DenseChromaRetriever(db_path=tmp_path / "nonexistent", collection_name="marketing_knowledge_v2")
    hits, status = missing.search("marketing")
    assert hits == []
    assert status.status == "unavailable"

    chroma_dir = tmp_path / "chromadb"
    client = chromadb.PersistentClient(path=str(chroma_dir))
    client.get_or_create_collection("marketing_knowledge_v2", embedding_function=SimpleHashEmbeddingFunction())

    empty_ret = DenseChromaRetriever(db_path=chroma_dir, collection_name="marketing_knowledge_v2")
    hits_e, status_e = empty_ret.search("marketing")
    assert hits_e == []
    assert status_e.status == "empty"


def test_dense_retriever_search_filtering_normalization_and_embedding_failure(tmp_path):
    chroma_dir = tmp_path / "chromadb"
    client = chromadb.PersistentClient(path=str(chroma_dir))
    col = client.get_or_create_collection("marketing_knowledge_v2", embedding_function=SimpleHashEmbeddingFunction())
    col.upsert(
        ids=["c1", "c2"],
        documents=[
            "TikTok creator campaign strategy for Galaxy S26",
            "Facebook retail promo for budget phones",
        ],
        metadatas=[
            {
                "knowledge_id": "k1",
                "source_id": "s1",
                "chunk_id": "c1",
                "knowledge_type": "BEST_PRACTICE",
                "domain": "advertising_promotion",
                "category": "social",
                "verification_status": "verified",
                "reliability_level": "INTERNAL_OPERATIONAL",
            },
            {
                "knowledge_id": "k2",
                "source_id": "s2",
                "chunk_id": "c2",
                "knowledge_type": "CASE_STUDY",
                "domain": "content_marketing",
                "category": "social",
                "verification_status": "unverified",
                "reliability_level": "UNVERIFIED_DRAFT",
            },
        ],
    )

    ret = DenseChromaRetriever(db_path=chroma_dir, collection_name="marketing_knowledge_v2")
    hits, status = ret.search(
        "TikTok Galaxy S26",
        top_k=5,
        filters={"verification_status": {"$ne": "unverified"}},
    )
    assert status.status == "ok"
    assert len(hits) == 1
    assert hits[0].chunk_id == "c1"
    assert hits[0].dense_rank == 1
    assert hits[0].dense_distance is not None
    assert 0.0 < hits[0].dense_similarity <= 1.0
    assert hits[0].retrieval_method == "dense"

    # Embedding failure is caught cleanly without leaking stack trace
    class BrokenEF:
        @staticmethod
        def name() -> str:
            return "simple_hash"

        def __call__(self, input):
            raise RuntimeError("embedding boom")

        def embed_query(self, input):
            raise RuntimeError("embedding boom")

    broken = DenseChromaRetriever(db_path=chroma_dir, collection_name="marketing_knowledge_v2", embedding_fn=BrokenEF())
    b_hits, b_status = broken.search("TikTok")
    assert b_hits == []
    assert b_status.status == "error"
    assert "embedding boom" in (b_status.error or "")
