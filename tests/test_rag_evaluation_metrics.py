from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from src.config import PROJECT_ROOT
from src.rag.evaluation import (
    EvaluationDataset,
    QueryEvaluationRecord,
    compute_abstention_metrics,
    compute_grounding_metrics,
    ndcg_at_k,
    percentile_ms,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    validate_dataset,
)


def test_precision_and_recall_at_k_hand_calculated():
    retrieved = ["doc_a", "doc_a", "doc_b", "doc_c", "doc_d", "doc_e"]
    relevant = {"doc_a", "doc_c", "doc_f"}

    # Deduplicated order: [doc_a, doc_b, doc_c, doc_d, doc_e]
    # Top-3: [doc_a, doc_b, doc_c] -> 2 hits
    assert precision_at_k(retrieved, relevant, 3) == pytest.approx(2 / 3, abs=1e-6)
    assert recall_at_k(retrieved, relevant, 3) == pytest.approx(2 / 3, abs=1e-6)
    # Top-5: [doc_a, doc_b, doc_c, doc_d, doc_e] -> 2 hits
    assert precision_at_k(retrieved, relevant, 5) == pytest.approx(2 / 5, abs=1e-6)
    assert recall_at_k(retrieved, relevant, 5) == pytest.approx(2 / 3, abs=1e-6)

    assert precision_at_k([], relevant, 3) == 0.0
    assert recall_at_k(["doc_a"], set(), 3) == 0.0
    assert precision_at_k(retrieved, relevant, 0) == 0.0


def test_reciprocal_rank_hand_calculated():
    assert reciprocal_rank(["x", "y", "z"], {"z"}) == pytest.approx(1 / 3, abs=1e-6)
    assert reciprocal_rank(["x", "x", "z"], {"z"}) == pytest.approx(1 / 2, abs=1e-6)
    assert reciprocal_rank(["x", "y"], {"z"}) == 0.0
    assert reciprocal_rank(["x"], set()) == 0.0


def test_ndcg_at_5_graded_relevance():
    grades = {"d1": 2, "d2": 1, "d3": 0}
    # Ideal order: [d1(2), d2(1)]
    idcg = (2**2 - 1) / math.log2(2) + (2**1 - 1) / math.log2(3)
    # Retrieved order: [d3(0), d2(1), d1(2)]
    dcg = (2**1 - 1) / math.log2(3) + (2**2 - 1) / math.log2(4)
    assert ndcg_at_k(["d3", "d2", "d1"], grades, k=5) == pytest.approx(dcg / idcg, abs=1e-6)
    assert ndcg_at_k(["d1", "d2"], grades, k=5) == pytest.approx(1.0, abs=1e-6)
    assert ndcg_at_k([], grades, k=5) == 0.0
    assert ndcg_at_k(["d1"], {}, k=5) == 0.0


def test_compute_abstention_metrics_cases():
    # (expected_unanswerable, actual_abstained)
    # TP=2, FP=1, FN=1, TN=2
    preds = [
        (True, True),
        (True, True),
        (False, True),
        (True, False),
        (False, False),
        (False, False),
    ]
    m = compute_abstention_metrics(preds)
    assert (m.tp, m.fp, m.fn, m.tn) == (2, 1, 1, 2)
    assert m.precision == pytest.approx(2 / 3, abs=1e-6)
    assert m.recall == pytest.approx(2 / 3, abs=1e-6)
    assert m.f1 == pytest.approx(2 / 3, abs=1e-6)
    assert m.false_abstention_rate == pytest.approx(1 / 3, abs=1e-6)
    assert m.unsafe_answer_rate == pytest.approx(1 / 3, abs=1e-6)

    # Zero-division safety
    empty = compute_abstention_metrics([])
    assert empty.precision == 0.0
    assert empty.recall == 0.0
    assert empty.f1 == 0.0


def test_compute_grounding_metrics_and_percentiles():
    recs = [
        QueryEvaluationRecord(
            query_id="q1",
            category="brand_campaign_prose",
            language="en",
            track="track_b",
            retrieval_mode="hybrid",
            expected_answerability="answerable",
            expected_knowledge_type="CASE_STUDY",
            expected_domain="advertising_promotion",
            valid_citations=4,
            invalid_citations=1,
            aligned_citations=3,
            total_claims=2,
            supported_claims=2,
            unsupported_claims=0,
            probe_correct=2,
            probe_total=2,
            probe_expected_unsupported=1,
            probe_detected_unsupported=1,
        ),
        QueryEvaluationRecord(
            query_id="q2",
            category="abstention_unanswerable",
            language="vi",
            track="track_b",
            retrieval_mode="hybrid",
            expected_answerability="unanswerable",
            expected_knowledge_type="METRIC",
            expected_domain="advertising_promotion",
            valid_citations=0,
            invalid_citations=0,
            aligned_citations=0,
            total_claims=2,
            supported_claims=0,
            unsupported_claims=2,
            probe_correct=1,
            probe_total=2,
            probe_expected_unsupported=1,
            probe_detected_unsupported=0,
        ),
    ]
    g = compute_grounding_metrics(recs)
    assert g.citation_accuracy == pytest.approx(4 / 5, abs=1e-6)
    assert g.citation_source_alignment == pytest.approx(3 / 4, abs=1e-6)
    assert g.evidence_grounding == pytest.approx(1.0, abs=1e-6)
    assert g.unsupported_claim_rate == pytest.approx(2 / 4, abs=1e-6)
    assert g.probe_grounding_accuracy == pytest.approx(3 / 4, abs=1e-6)
    assert g.probe_unsupported_detection_rate == pytest.approx(1 / 2, abs=1e-6)

    assert percentile_ms([10.0, 20.0, 30.0, 40.0, 50.0], 50.0) == pytest.approx(30.0)
    assert percentile_ms([10.0, 20.0, 30.0, 40.0, 50.0], 95.0) == pytest.approx(48.0)
    assert percentile_ms([], 95.0) == 0.0


def test_frozen_dataset_integrity_and_quotas():
    dataset_path = PROJECT_ROOT / "benchmarks" / "rag" / "dataset.json"
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    dataset = EvaluationDataset.model_validate(raw)

    assert 65 <= len(dataset.items) <= 80
    assert len(dataset.items) == 74
    errors = validate_dataset(dataset)
    assert errors == []
