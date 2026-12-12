from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.core.tool_registry import build_default_tool_registry
from src.rag.abstention import AbstentionStatus
from src.rag.bootstrap import bootstrap_knowledge_v2
from src.rag.runtime_adapter import RetrievalGateway, resolve_rag_v2_enabled
from src.rag.service import KnowledgeRAGService


def test_resolve_rag_v2_enabled_precedence(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("RAG_V2_ENABLED", raising=False)
    assert resolve_rag_v2_enabled(override=None, settings={"retrieval": {"rag_v2_enabled": False}}) is False
    assert resolve_rag_v2_enabled(override=None, settings={"retrieval": {"rag_v2_enabled": True}}) is True

    monkeypatch.setenv("RAG_V2_ENABLED", "true")
    assert resolve_rag_v2_enabled(override=None, settings={"retrieval": {"rag_v2_enabled": False}}) is True
    assert resolve_rag_v2_enabled(override=False, settings={"retrieval": {"rag_v2_enabled": True}}) is False


def test_retrieval_gateway_lazy_init_when_disabled(tmp_path: Path):
    lifecycle_db = tmp_path / "should_not_exist.db"

    class _LegacyStub:
        def count(self) -> int:
            return 2

        def search(self, query: str, **kwargs: Any) -> str:
            return f"legacy_v1:{query}"

    gw = RetrievalGateway(
        rag_v2_enabled=False,
        lifecycle_db_path=lifecycle_db,
        chroma_db_path=tmp_path / "chromadb",
        legacy_vector_db_getter=lambda: _LegacyStub(),
    )
    assert gw.is_rag_v2_enabled() is False
    bundle = gw.retrieve("Di Dong Viet brand positioning")
    assert bundle.engine == "rag_v1"
    assert bundle.formatted_context == "legacy_v1:Di Dong Viet brand positioning"
    assert not lifecycle_db.exists()


def test_tool_registry_vector_search_and_knowledge_search(tmp_path: Path):
    summary = bootstrap_knowledge_v2(output_dir=tmp_path, collection_name="marketing_knowledge_v2")
    assert summary["ingested"] == 9
    assert summary["published_chunks"] > 0

    gw = RetrievalGateway(
        rag_v2_enabled=True,
        lifecycle_db_path=tmp_path / "knowledge_lifecycle.db",
        chroma_db_path=tmp_path / "chromadb",
        bm25_index_path=tmp_path / "chromadb" / "bm25_index_v2.json",
    )
    registry = build_default_tool_registry(retrieval_gateway=gw)
    assert "vector_search" in registry.list_tools()
    assert "knowledge_search" in registry.list_tools()

    v_res = registry.execute("vector_search", {"query": "Galaxy S26 Ultra Titan"})
    assert v_res.ok is True
    assert isinstance(v_res.data, str)
    assert "[CIT:" in v_res.data

    k_res = registry.execute("knowledge_search", {"query": "ASP formula", "knowledge_types": ["FORMULA"]})
    assert k_res.ok is True
    assert isinstance(k_res.data, dict)
    assert k_res.data["engine"] == "rag_v2"
    assert len(k_res.data["citations"]) >= 1


def test_bounded_degradation_when_backends_unavailable(tmp_path: Path):
    # Empty unbootstrapped directory -> Dense & BM25 both unavailable for prose query
    svc = KnowledgeRAGService(
        lifecycle_db_path=tmp_path / "empty_lifecycle.db",
        chroma_db_path=tmp_path / "missing_chroma",
        bm25_index_path=tmp_path / "missing_bm25.json",
    )
    gw = RetrievalGateway(rag_v2_enabled=True, rag_service=svc)
    bundle = gw.retrieve("Galaxy S26 Ultra TikTok campaign playbook", knowledge_types=["CASE_STUDY"])
    assert bundle.engine == "rag_v2"
    assert bundle.formatted_context == ""
    assert bundle.abstention is not None
    assert bundle.abstention["can_answer"] is False
    assert bundle.abstention["status"] == AbstentionStatus.INSUFFICIENT_EVIDENCE.value
