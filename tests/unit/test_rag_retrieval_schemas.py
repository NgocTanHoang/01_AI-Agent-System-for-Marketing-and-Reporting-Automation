from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.rag.schemas import RetrievalConfiguration, RetrievalHit, RetrievalResponse, RetrievalTrace


def test_retrieval_configuration_validation_rejects_invalid_weights_and_k():
    cfg = RetrievalConfiguration.from_settings()
    assert cfg.retrieval_mode == "hybrid"
    assert cfg.rrf_k == 60
    assert cfg.dense_weight == 0.5
    assert cfg.bm25_weight == 0.5
    assert cfg.max_chunks_per_source == 2

    with pytest.raises(ValidationError, match="both be zero"):
        RetrievalConfiguration(dense_weight=0.0, bm25_weight=0.0)

    with pytest.raises(ValidationError):
        RetrievalConfiguration(dense_weight=float("nan"), bm25_weight=0.5)

    with pytest.raises(ValidationError, match="finite"):
        RetrievalConfiguration(dense_weight=float("inf"), bm25_weight=0.5)

    with pytest.raises(ValidationError):
        RetrievalConfiguration(final_top_k=0)


def test_retrieval_hit_and_response_contracts():
    hit = RetrievalHit(
        document_id="doc1",
        chunk_id="chunk1",
        content="Sample marketing content",
        retrieval_method="hybrid",
    )
    assert hit.dense_rank is None
    assert hit.bm25_rank is None
    assert hit.rrf_score is None
    assert hit.is_verified_evidence is True

    resp = RetrievalResponse(
        query="ASP vs AOV",
        retrieval_mode="hybrid",
        results=[hit],
        total_results=1,
        retrieval_trace=RetrievalTrace(final_result_ids=["chunk1"]),
    )
    assert resp.degraded is False
    assert resp.retrieval_trace.final_result_ids == ["chunk1"]
