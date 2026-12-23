from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.config import DATA_DIR, PROJECT_ROOT, load_pipeline_settings
from src.rag.evaluation import (
    EvaluationDataset,
    RAGEvaluationRunner,
    assert_isolated_paths,
    render_markdown_report,
    resolve_embedding_function,
    save_json_report,
)


def test_assert_isolated_paths_rejects_production_paths(tmp_path: Path):
    with pytest.raises(RuntimeError, match="Isolation violation"):
        assert_isolated_paths(
            tmp_path,
            DATA_DIR / "knowledge_lifecycle.db",
            tmp_path / "chromadb",
            tmp_path / "bm25.json",
        )
    with pytest.raises(RuntimeError, match="Isolation violation"):
        assert_isolated_paths(
            tmp_path,
            tmp_path / "lifecycle.db",
            DATA_DIR / "chromadb",
            tmp_path / "bm25.json",
        )


def test_offline_embedding_guard_blocks_missing_hf_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    with pytest.raises(RuntimeError, match="Offline guard blocked"):
        resolve_embedding_function("sentence_transformer", offline_only=True)
    with pytest.raises(RuntimeError, match="Offline guard blocked"):
        resolve_embedding_function("onnx_minilm", offline_only=True)


def test_runner_isolated_deterministic_and_preserves_production(tmp_path: Path):
    dataset_path = PROJECT_ROOT / "benchmarks" / "rag" / "dataset.json"
    ds = EvaluationDataset.model_validate(json.loads(dataset_path.read_text(encoding="utf-8")))
    by_id = {it.query_id: it for it in ds.items}
    # Compact deterministic slice spanning prose, concept, formula, benchmark, and abstention
    slice_items = [
        by_id["M4-PROSE-01"],
        by_id["M4-PROSE-08"],
        by_id["M4-CONC-01"],
        by_id["M4-FORM-01"],
        by_id["M4-RULE-05"],
        by_id["M4-ABST-01"],
        by_id["M4-ABST-08"],
        by_id["M4-ABST-12"],
    ]

    prod_lifecycle_db = DATA_DIR / "knowledge_lifecycle.db"
    existed_before = prod_lifecycle_db.exists()

    runner = RAGEvaluationRunner(dataset_path=dataset_path, embedding_backend="hash", offline_only=True)
    rep1 = runner.run(work_dir=tmp_path / "run1", modes=("dense", "bm25", "hybrid"), items_override=slice_items)
    rep2 = runner.run(work_dir=tmp_path / "run2", modes=("dense", "bm25", "hybrid"), items_override=slice_items)

    assert len(rep1.results) == 6  # 3 modes x 2 tracks
    assert rep1.index_footprint.published_source_count == 15
    assert rep1.index_footprint.indexed_chunk_count > 0
    assert rep1.index_footprint.build_peak_memory_kb > 0

    for r1, r2 in zip(rep1.results, rep2.results):
        assert r1.track == r2.track
        assert r1.retrieval_mode == r2.retrieval_mode
        assert r1.ir_metrics == r2.ir_metrics
        assert r1.abstention_metrics == r2.abstention_metrics
        assert r1.grounding_metrics == r2.grounding_metrics

    json_out = tmp_path / "out" / "report.json"
    save_json_report(rep1, json_out)
    assert json_out.exists()
    md = render_markdown_report(rep1)
    assert "Track A" in md and "Track B" in md and "`hybrid`" in md

    # Production safety assertions
    assert prod_lifecycle_db.exists() == existed_before
    settings = load_pipeline_settings()
    assert bool((settings.get("retrieval") or {}).get("rag_v2_enabled", False)) is False
