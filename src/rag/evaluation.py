from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import shutil
import tempfile
import time
import tracemalloc
from collections import defaultdict
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence

import chromadb
from pydantic import BaseModel, Field

from src.config import CONFIG_DIR, DATA_DIR, PROJECT_ROOT
from src.core.knowledge.registry import MarketingDomainIntelligenceLayer
from src.core.knowledge.taxonomy import KnowledgeType, MarketingDomain
from src.rag.abstention import AbstentionStatus
from src.rag.bm25 import BM25OkapiIndex
from src.rag.dense_retriever import DenseChromaRetriever
from src.rag.hybrid_retriever import HybridKnowledgeRetriever
from src.rag.lifecycle_store import LifecycleStatus
from src.rag.schemas import (
    ChunkProvenance,
    KnowledgeChunk,
    RetrievalConfiguration,
    RetrievalHit,
    RetrievalMode,
    RetrievalRequest,
    RetrievalResponse,
    utc_now_iso,
)
from src.rag.service import KnowledgeRAGService
from src.vector_db import SimpleHashEmbeddingFunction

EmbeddingBackend = Literal["hash", "sentence_transformer", "onnx_minilm"]
EvaluationTrack = Literal["both", "corpus_only", "service_only"]
AnswerabilityLabel = Literal["answerable", "unanswerable"]


class ProbeClaim(BaseModel):
    text: str = Field(..., min_length=1)
    expected_supported: bool


class EvaluationItem(BaseModel):
    query_id: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    language: Literal["vi", "en"]
    evaluation_track: EvaluationTrack = "both"
    query: str = Field(..., min_length=1)
    expected_knowledge_type: str = Field(..., min_length=1)
    expected_domain: str = Field(..., min_length=1)
    relevant_knowledge_ids: list[str] = Field(default_factory=list)
    relevant_source_ids: list[str] = Field(default_factory=list)
    relevance_grades: dict[str, int] = Field(default_factory=dict)
    expected_answerability: AnswerabilityLabel
    expected_abstention_status: str | None = None
    ground_truth: str = Field(..., min_length=1)
    evaluation_notes: str = Field(..., min_length=1)
    request_overrides: dict[str, Any] = Field(default_factory=dict)
    probe_claims: list[ProbeClaim] = Field(default_factory=list)


class EvaluationDataset(BaseModel):
    dataset_version: str = Field(..., min_length=1)
    created_date: str = Field(..., min_length=1)
    authoring_protocol: str = Field(..., min_length=1)
    corpus_manifest: dict[str, str] = Field(default_factory=dict)
    items: list[EvaluationItem] = Field(default_factory=list)


class IRMetrics(BaseModel):
    evaluated_queries: int = 0
    precision_at_3: float = 0.0
    precision_at_5: float = 0.0
    recall_at_3: float = 0.0
    recall_at_5: float = 0.0
    mrr: float = 0.0
    ndcg_at_5: float = 0.0
    knowledge_type_primary_accuracy: float = 0.0
    knowledge_type_any_accuracy: float = 0.0
    domain_relevance_accuracy: float = 0.0
    hit_domain_alignment: float = 0.0


class AbstentionMetrics(BaseModel):
    total_queries: int = 0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    false_abstention_rate: float = 0.0
    unsafe_answer_rate: float = 0.0


class GroundingMetrics(BaseModel):
    citation_accuracy: float = 0.0
    citation_source_alignment: float = 0.0
    evidence_grounding: float = 0.0
    unsupported_claim_rate: float = 0.0
    total_valid_citations: int = 0
    total_invalid_citations: int = 0
    total_claims: int = 0
    total_unsupported_claims: int = 0
    probe_total_claims: int = 0
    probe_grounding_accuracy: float = 0.0
    probe_unsupported_detection_rate: float = 0.0


class PerformanceSnapshot(BaseModel):
    latency_p50_ms: float = 0.0
    latency_p95_ms: float = 0.0
    latency_mean_ms: float = 0.0
    sample_count: int = 0


class IndexFootprint(BaseModel):
    lifecycle_ingest_time_ms: float = 0.0
    dense_index_time_ms: float = 0.0
    bm25_index_time_ms: float = 0.0
    total_build_time_ms: float = 0.0
    chroma_dir_bytes: int = 0
    bm25_json_bytes: int = 0
    lifecycle_db_bytes: int = 0
    total_index_bytes: int = 0
    build_peak_memory_kb: float = 0.0
    query_peak_memory_kb: float = 0.0
    indexed_chunk_count: int = 0
    published_source_count: int = 0


class QueryEvaluationRecord(BaseModel):
    query_id: str
    category: str
    language: str
    track: Literal["track_a", "track_b"]
    retrieval_mode: RetrievalMode
    expected_answerability: AnswerabilityLabel
    expected_knowledge_type: str
    expected_domain: str
    selected_knowledge_types: list[str] = Field(default_factory=list)
    selected_domains: list[str] = Field(default_factory=list)
    retrieved_entity_ids: list[str] = Field(default_factory=list)
    relevant_entity_ids: list[str] = Field(default_factory=list)
    precision_at_3: float = 0.0
    precision_at_5: float = 0.0
    recall_at_3: float = 0.0
    recall_at_5: float = 0.0
    reciprocal_rank: float = 0.0
    ndcg_at_5: float = 0.0
    knowledge_type_primary_match: bool = False
    knowledge_type_any_match: bool = False
    domain_match: bool = False
    hit_domain_alignment: float = 0.0
    actual_abstained: bool = False
    abstention_status: str | None = None
    valid_citations: int = 0
    invalid_citations: int = 0
    aligned_citations: int = 0
    total_claims: int = 0
    supported_claims: int = 0
    unsupported_claims: int = 0
    probe_correct: int = 0
    probe_total: int = 0
    probe_expected_unsupported: int = 0
    probe_detected_unsupported: int = 0
    latency_ms: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class TrackModeResult(BaseModel):
    track: Literal["track_a", "track_b"]
    retrieval_mode: RetrievalMode
    ir_metrics: IRMetrics
    abstention_metrics: AbstentionMetrics | None = None
    grounding_metrics: GroundingMetrics | None = None
    performance: PerformanceSnapshot
    by_category: dict[str, IRMetrics] = Field(default_factory=dict)
    by_knowledge_type: dict[str, IRMetrics] = Field(default_factory=dict)


class BenchmarkReport(BaseModel):
    report_version: str = "1.0.0"
    generated_at: str = Field(default_factory=utc_now_iso)
    dataset_version: str
    total_dataset_items: int
    embedding_backend: EmbeddingBackend
    offline_only: bool = True
    isolated_work_dir: str
    index_footprint: IndexFootprint
    results: list[TrackModeResult] = Field(default_factory=list)
    query_records: list[QueryEvaluationRecord] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Pure Stateless Metric Functions
# ---------------------------------------------------------------------------

def _dedupe_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def precision_at_k(retrieved_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    """Compute Precision@k over deduplicated ranked entity IDs."""
    if k <= 0:
        return 0.0
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    if not relevant_ids:
        return 0.0
    hits = sum(1 for item in top_k if item in relevant_ids)
    return round(hits / float(k), 6)


def recall_at_k(retrieved_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    """Compute Recall@k over deduplicated ranked entity IDs."""
    if k <= 0 or not relevant_ids:
        return 0.0
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    hits = sum(1 for item in top_k if item in relevant_ids)
    return round(hits / float(len(relevant_ids)), 6)


def reciprocal_rank(retrieved_ids: Sequence[str], relevant_ids: set[str]) -> float:
    """Compute Reciprocal Rank (1 / rank of first relevant hit, 1-indexed)."""
    if not relevant_ids:
        return 0.0
    deduped = _dedupe_preserve_order(retrieved_ids)
    for idx, item in enumerate(deduped, start=1):
        if item in relevant_ids:
            return round(1.0 / float(idx), 6)
    return 0.0


def ndcg_at_k(
    retrieved_ids: Sequence[str],
    relevance_grades: Mapping[str, int],
    k: int = 5,
) -> float:
    """Compute NDCG@k using graded relevance labels (e.g., 0, 1, 2)."""
    if k <= 0 or not relevance_grades:
        return 0.0
    positive_grades = sorted((g for g in relevance_grades.values() if g > 0), reverse=True)[:k]
    if not positive_grades:
        return 0.0

    idcg = sum(((2 ** grade) - 1) / math.log2(idx + 1) for idx, grade in enumerate(positive_grades, start=1))
    if idcg <= 0.0:
        return 0.0

    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    dcg = 0.0
    for idx, item in enumerate(top_k, start=1):
        grade = max(0, int(relevance_grades.get(item, 0)))
        if grade > 0:
            dcg += ((2 ** grade) - 1) / math.log2(idx + 1)
    return round(dcg / idcg, 6)


def percentile_ms(samples: Sequence[float], pct: float) -> float:
    """Compute linear-interpolated percentile (0-100) over latency samples."""
    if not samples:
        return 0.0
    ordered = sorted(float(x) for x in samples)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    clamped = max(0.0, min(100.0, float(pct)))
    pos = (clamped / 100.0) * (len(ordered) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(ordered[lo], 4)
    frac = pos - lo
    val = ordered[lo] + frac * (ordered[hi] - ordered[lo])
    return round(val, 4)


def compute_abstention_metrics(predictions: Sequence[tuple[bool, bool]]) -> AbstentionMetrics:
    """
    Compute Abstention Precision/Recall/F1 where positive class = abstained.
    Each tuple in predictions is (expected_unanswerable, actual_abstained).
    """
    tp = fp = fn = tn = 0
    for expected_unans, actual_abst in predictions:
        if expected_unans and actual_abst:
            tp += 1
        elif not expected_unans and actual_abst:
            fp += 1
        elif expected_unans and not actual_abst:
            fn += 1
        else:
            tn += 1

    precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    false_abstention_rate = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    unsafe_answer_rate = (fn / (tp + fn)) if (tp + fn) > 0 else 0.0
    return AbstentionMetrics(
        total_queries=len(predictions),
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=round(precision, 6),
        recall=round(recall, 6),
        f1=round(f1, 6),
        false_abstention_rate=round(false_abstention_rate, 6),
        unsafe_answer_rate=round(unsafe_answer_rate, 6),
    )


def compute_grounding_metrics(records: Sequence[QueryEvaluationRecord]) -> GroundingMetrics:
    """Aggregate citation accuracy, evidence grounding, unsupported claim rate, and probe metrics."""
    valid_c = sum(r.valid_citations for r in records)
    invalid_c = sum(r.invalid_citations for r in records)
    aligned_c = sum(r.aligned_citations for r in records if r.expected_answerability == "answerable")
    valid_c_ans = sum(r.valid_citations for r in records if r.expected_answerability == "answerable")

    answerable_recs = [r for r in records if r.expected_answerability == "answerable"]
    total_claims = sum(r.total_claims for r in answerable_recs)
    supported_claims = sum(r.supported_claims for r in answerable_recs)
    unsupported_claims = sum(r.unsupported_claims for r in records)
    all_claims = sum(r.total_claims for r in records)

    probe_total = sum(r.probe_total for r in records)
    probe_correct = sum(r.probe_correct for r in records)
    probe_exp_unsup = sum(r.probe_expected_unsupported for r in records)
    probe_det_unsup = sum(r.probe_detected_unsupported for r in records)

    return GroundingMetrics(
        citation_accuracy=round(valid_c / (valid_c + invalid_c), 6) if (valid_c + invalid_c) > 0 else 0.0,
        citation_source_alignment=round(aligned_c / valid_c_ans, 6) if valid_c_ans > 0 else 0.0,
        evidence_grounding=round(supported_claims / total_claims, 6) if total_claims > 0 else 0.0,
        unsupported_claim_rate=round(unsupported_claims / all_claims, 6) if all_claims > 0 else 0.0,
        total_valid_citations=valid_c,
        total_invalid_citations=invalid_c,
        total_claims=all_claims,
        total_unsupported_claims=unsupported_claims,
        probe_total_claims=probe_total,
        probe_grounding_accuracy=round(probe_correct / probe_total, 6) if probe_total > 0 else 0.0,
        probe_unsupported_detection_rate=round(probe_det_unsup / probe_exp_unsup, 6) if probe_exp_unsup > 0 else 0.0,
    )


# ---------------------------------------------------------------------------
# Isolation, Offline Embedding Guard & Dataset Validation
# ---------------------------------------------------------------------------

def assert_isolated_paths(
    work_dir: Path,
    lifecycle_db_path: Path,
    chroma_db_path: Path,
    bm25_index_path: Path,
) -> None:
    """Verify evaluation storage paths are strictly isolated from production DATA_DIR artifacts."""
    prod_chroma = (DATA_DIR / "chromadb").resolve()
    prod_lifecycle = (DATA_DIR / "knowledge_lifecycle.db").resolve()
    prod_bm25 = (DATA_DIR / "chromadb" / "bm25_index_v2.json").resolve()

    for label, candidate in (
        ("work_dir", work_dir),
        ("lifecycle_db_path", lifecycle_db_path),
        ("chroma_db_path", chroma_db_path),
        ("bm25_index_path", bm25_index_path),
    ):
        resolved = candidate.resolve()
        if resolved in {prod_chroma, prod_lifecycle, prod_bm25}:
            raise RuntimeError(f"Isolation violation: {label} resolves to protected production path '{resolved}'.")
        if resolved == DATA_DIR.resolve() or prod_chroma in resolved.parents:
            raise RuntimeError(f"Isolation violation: {label} resides inside protected DATA_DIR/chromadb '{resolved}'.")


def resolve_embedding_function(
    backend: EmbeddingBackend = "hash",
    *,
    offline_only: bool = True,
) -> Any:
    """
    Resolve an embedding function without triggering network downloads when offline_only=True.
    Defaults to SimpleHashEmbeddingFunction ('hash') for deterministic offline CI runs.
    """
    if backend == "hash":
        return SimpleHashEmbeddingFunction()

    if backend == "sentence_transformer":
        model_id = "all-MiniLM-L6-v2"
        if offline_only:
            hf_hub = Path.home() / ".cache" / "huggingface" / "hub" / f"models--sentence-transformers--{model_id}"
            weight_files = (
                [
                    p
                    for p in hf_hub.rglob("*")
                    if p.is_file() and p.name in {"model.safetensors", "pytorch_model.bin"} and p.stat().st_size > 1_000_000
                ]
                if hf_hub.exists()
                else []
            )
            if not weight_files:
                raise RuntimeError(
                    "Offline guard blocked 'sentence_transformer': local HuggingFace weight cache for "
                    f"'{model_id}' is missing or incomplete at '{hf_hub}'. Use embedding_backend='hash' or pre-cache weights."
                )
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

        return SentenceTransformerEmbeddingFunction(model_name=model_id, local_files_only=offline_only)

    if backend == "onnx_minilm":
        if offline_only:
            onnx_dir = Path.home() / ".cache" / "chroma" / "onnx_models" / "all-MiniLM-L6-v2"
            model_file = onnx_dir / "onnx" / "model.onnx"
            if not model_file.exists() or model_file.stat().st_size < 1_000_000:
                raise RuntimeError(
                    "Offline guard blocked 'onnx_minilm': extracted local ONNX model not found at "
                    f"'{model_file}'. Use embedding_backend='hash' or pre-extract the ONNX archive."
                )
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

        return ONNXMiniLM_L6_V2()

    raise ValueError(f"Unsupported embedding backend: {backend!r}")


_CATEGORY_QUOTAS: dict[str, tuple[int, int]] = {
    "brand_campaign_prose": (15, 18),
    "concepts_terminology": (10, 12),
    "frameworks": (10, 12),
    "formulas_metrics": (10, 12),
    "decision_rules_benchmarks": (8, 10),
    "abstention_unanswerable": (12, 16),
}


def validate_dataset(
    dataset: EvaluationDataset,
    *,
    corpus_root: Path = PROJECT_ROOT / "benchmarks" / "rag" / "corpus",
    knowledge_dir: Path = CONFIG_DIR / "knowledge",
    raw_marketing_dir: Path = PROJECT_ROOT / "data" / "raw" / "marketing_content",
) -> list[str]:
    """Validate dataset quotas, bilingual coverage, uniqueness, taxonomy enums, and corpus ID references."""
    errors: list[str] = []
    items = dataset.items
    if not (65 <= len(items) <= 80):
        errors.append(f"Dataset item count must be between 65 and 80 (got {len(items)}).")

    seen_qids: set[str] = set()
    seen_queries: set[str] = set()
    cat_counts: dict[str, int] = defaultdict(int)
    cat_langs: dict[str, set[str]] = defaultdict(set)

    # Load combined YAML knowledge items into a temp dir to verify IDs without side effects
    with tempfile.TemporaryDirectory(prefix="rag_m4_validate_") as td:
        tmp_kdir = Path(td)
        for folder in (knowledge_dir, corpus_root / "knowledge_yaml"):
            if folder.exists():
                for yml in folder.glob("*.yaml"):
                    shutil.copy2(yml, tmp_kdir / yml.name)
        layer = MarketingDomainIntelligenceLayer(tmp_kdir)
        valid_knowledge_ids = set(layer._items.keys())

    manifest_path = corpus_root / "manifest.json"
    published_source_ids: set[str] = set()
    all_manifest_source_ids: set[str] = set()
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest.get("sources", []):
            sid = str(entry.get("source_id") or "")
            kid = str(entry.get("knowledge_id") or "")
            if sid:
                all_manifest_source_ids.add(sid)
                if entry.get("lifecycle_state") == "PUBLISHED":
                    published_source_ids.add(sid)
                    if kid:
                        valid_knowledge_ids.add(kid)
                # Verify source file exists
                root = raw_marketing_dir if entry.get("file_root") == "raw_marketing" else (corpus_root / "prose")
                fpath = root / str(entry.get("filename") or "")
                if not fpath.exists():
                    errors.append(f"Manifest source '{sid}' references missing file '{fpath}'.")
    else:
        errors.append(f"Missing corpus manifest: '{manifest_path}'.")

    valid_ktypes = {kt.value for kt in KnowledgeType}
    valid_domains = {d.value for d in MarketingDomain}

    for item in items:
        if item.query_id in seen_qids:
            errors.append(f"Duplicate query_id: '{item.query_id}'.")
        seen_qids.add(item.query_id)

        norm_q = item.query.strip().lower()
        if norm_q in seen_queries:
            errors.append(f"Duplicate query text at '{item.query_id}'.")
        seen_queries.add(norm_q)

        cat_counts[item.category] += 1
        cat_langs[item.category].add(item.language)

        if item.expected_knowledge_type not in valid_ktypes:
            errors.append(f"{item.query_id}: invalid expected_knowledge_type '{item.expected_knowledge_type}'.")
        if item.expected_domain not in valid_domains:
            errors.append(f"{item.query_id}: invalid expected_domain '{item.expected_domain}'.")

        if item.expected_answerability == "answerable":
            if not item.relevant_knowledge_ids and not item.relevant_source_ids:
                errors.append(f"{item.query_id}: answerable item must list relevant_knowledge_ids or relevant_source_ids.")
            for kid in item.relevant_knowledge_ids:
                if kid not in valid_knowledge_ids:
                    errors.append(f"{item.query_id}: unknown relevant_knowledge_id '{kid}'.")
            for sid in item.relevant_source_ids:
                if sid != "knowledge_registry" and sid not in published_source_ids:
                    errors.append(f"{item.query_id}: unknown or non-PUBLISHED relevant_source_id '{sid}'.")
        else:
            # Unanswerable items should not reference PUBLISHED sources unless testing CONFLICTING_EVIDENCE
            if item.expected_abstention_status != AbstentionStatus.CONFLICTING_EVIDENCE.value:
                for sid in item.relevant_source_ids:
                    if sid in published_source_ids or sid == "knowledge_registry":
                        errors.append(
                            f"{item.query_id}: non-conflict unanswerable item should not reference published '{sid}'."
                        )

    for cat, (low, high) in _CATEGORY_QUOTAS.items():
        cnt = cat_counts.get(cat, 0)
        if not (low <= cnt <= high):
            errors.append(f"Category '{cat}' count {cnt} outside required range [{low}, {high}].")
        if cat_langs.get(cat, set()) != {"vi", "en"}:
            errors.append(f"Category '{cat}' must include both 'vi' and 'en' items (got {sorted(cat_langs.get(cat, set()))}).")

    return errors


# ---------------------------------------------------------------------------
# Entity Mapping & Chunking Helpers
# ---------------------------------------------------------------------------

def _item_relevant_entities(item: EvaluationItem) -> set[str]:
    """Build deduplicated canonical entity IDs for an evaluation item."""
    entities: set[str] = set()
    source_set = {s for s in item.relevant_source_ids if s != "knowledge_registry"}
    entities.update(source_set)
    for kid in item.relevant_knowledge_ids:
        if kid.startswith("doc.") and kid[4:] in source_set:
            continue
        entities.add(kid)
    return entities


def _item_relevance_grades(item: EvaluationItem) -> dict[str, int]:
    """Normalize relevance_grades keys to match canonical entity IDs."""
    grades: dict[str, int] = {}
    for key, grade in item.relevance_grades.items():
        canon = key[4:] if key.startswith("doc.") else key
        grades[canon] = max(grades.get(canon, 0), int(grade))
    for ent in _item_relevant_entities(item):
        grades.setdefault(ent, 2 if item.expected_answerability == "answerable" else 1)
    return grades


def _hit_entity_id(hit: RetrievalHit) -> str:
    if hit.source_id == "knowledge_registry":
        return str(hit.knowledge_id or hit.chunk_id)
    return str(hit.source_id or hit.knowledge_id or hit.chunk_id)


def _chunk_text_deterministically(text: str, *, max_chars: int = 550) -> list[str]:
    paragraphs = [p.strip() for p in (text or "").replace("\r\n", "\n").split("\n\n") if p.strip()]
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        if len(para) <= max_chars:
            if buf and len(buf) + len(para) + 2 <= max_chars:
                buf = f"{buf}\n\n{para}"
            else:
                if buf:
                    chunks.append(buf)
                buf = para
        else:
            if buf:
                chunks.append(buf)
                buf = ""
            lines = [ln.strip() for ln in para.splitlines() if ln.strip()]
            line_buf = ""
            for ln in lines:
                if line_buf and len(line_buf) + len(ln) + 1 <= max_chars:
                    line_buf = f"{line_buf}\n{ln}"
                else:
                    if line_buf:
                        chunks.append(line_buf)
                    line_buf = ln
            if line_buf:
                chunks.append(line_buf)
    if buf:
        chunks.append(buf)
    return chunks or [text.strip()]


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


# ---------------------------------------------------------------------------
# Evaluation Runner
# ---------------------------------------------------------------------------

class RAGEvaluationRunner:
    """
    Deterministic, offline, tmp_path-isolated Dual-Track RAG evaluation runner.
    Compares Dense-only, BM25-only, and Hybrid RRF across IR, Grounding, Abstention, and Performance.
    """

    def __init__(
        self,
        *,
        dataset_path: Path = PROJECT_ROOT / "benchmarks" / "rag" / "dataset.json",
        corpus_root: Path = PROJECT_ROOT / "benchmarks" / "rag" / "corpus",
        knowledge_dir: Path = CONFIG_DIR / "knowledge",
        raw_marketing_dir: Path = PROJECT_ROOT / "data" / "raw" / "marketing_content",
        embedding_backend: EmbeddingBackend = "hash",
        offline_only: bool = True,
        retrieval_config: RetrievalConfiguration | None = None,
    ) -> None:
        self.dataset_path = Path(dataset_path)
        self.corpus_root = Path(corpus_root)
        self.knowledge_dir = Path(knowledge_dir)
        self.raw_marketing_dir = Path(raw_marketing_dir)
        self.embedding_backend: EmbeddingBackend = embedding_backend
        self.offline_only = offline_only
        self.retrieval_config = retrieval_config or RetrievalConfiguration()

    def load_dataset(self) -> EvaluationDataset:
        raw = json.loads(self.dataset_path.read_text(encoding="utf-8"))
        return EvaluationDataset.model_validate(raw)

    def _ingest_isolated_corpus(
        self,
        service: KnowledgeRAGService,
    ) -> tuple[float, float, float, int, int]:
        manifest_path = self.corpus_root / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        t_life_start = time.perf_counter()
        published_count = 0
        for entry in manifest.get("sources", []):
            source_id = str(entry["source_id"])
            root = self.raw_marketing_dir if entry["file_root"] == "raw_marketing" else (self.corpus_root / "prose")
            file_path = root / str(entry["filename"])
            raw_text = file_path.read_text(encoding="utf-8")
            text_chunks = _chunk_text_deterministically(raw_text)

            now_ts = utc_now_iso()
            chunk_objs: list[KnowledgeChunk] = []
            for idx, text_part in enumerate(text_chunks, start=1):
                cid = f"{source_id}::chunk_{idx:03d}"
                c_hash = hashlib.sha256(text_part.encode("utf-8")).hexdigest()
                prov = ChunkProvenance(
                    knowledge_id=str(entry["knowledge_id"]),
                    source_id=source_id,
                    knowledge_type=str(entry["knowledge_type"]),
                    domain=str(entry["domain"]),
                    category=str(entry["category"]),
                    source=str(entry["title"]),
                    version="1.0.0",
                    reliability_level=str(entry["reliability_level"]),
                    verification_status="verified" if entry["lifecycle_state"] == "PUBLISHED" else "unverified",
                    created_at=now_ts,
                    updated_at=now_ts,
                    source_tier=str(entry["source_tier"]),
                    origin_category=str(entry["origin_category"]),
                    chunk_id=cid,
                    section_path=f"section_{idx:03d}",
                    content_hash=c_hash,
                    file_format="txt",
                    chunk_index=idx - 1,
                    total_chunks=len(text_chunks),
                )
                chunk_objs.append(KnowledgeChunk(chunk_id=cid, text=text_part, provenance=prov))

            service.create_source(
                source_id=source_id,
                knowledge_id=str(entry["knowledge_id"]),
                title=str(entry["title"]),
                knowledge_type=str(entry["knowledge_type"]),
                domain=str(entry["domain"]),
                category=str(entry["category"]),
                source_ref=str(entry["filename"]),
                chunks=chunk_objs,
                actor="m4_eval_runner",
                reason="Isolated benchmark corpus ingestion",
                source_tier=str(entry["source_tier"]),
                origin_category=str(entry["origin_category"]),
                reliability_level=str(entry["reliability_level"]),
            )

            target_state = str(entry["lifecycle_state"])
            if target_state == LifecycleStatus.QUARANTINED.value:
                continue

            service.submit_for_review(source_id, actor="m4_eval_runner", reason="Submit for benchmark verification")
            service.verify_source(source_id, actor="m4_eval_runner", reason="Verified benchmark fixture")
            service.publish_source(source_id, actor="m4_eval_runner", reason="Published benchmark fixture")

            if target_state == LifecycleStatus.PUBLISHED.value:
                published_count += 1
            elif target_state == LifecycleStatus.DEPRECATED.value:
                service.deprecate_source(source_id, actor="m4_eval_runner", reason="Deprecated negative control")
            elif target_state == LifecycleStatus.ARCHIVED.value:
                service.archive_source(source_id, actor="m4_eval_runner", reason="Archived negative control")
            elif target_state == "SOFT_DELETED":
                service.soft_delete_source(source_id, actor="m4_eval_runner", reason="Soft-deleted negative control")

        lifecycle_ms = (time.perf_counter() - t_life_start) * 1000.0

        # Build Dense + BM25 from published canonical chunks with separate timing
        published_chunks = service.store.list_published_chunks()
        dense_t0 = time.perf_counter()
        service.chroma_db_path.mkdir(parents=True, exist_ok=True)
        chroma_client = chromadb.PersistentClient(path=str(service.chroma_db_path))
        col = chroma_client.get_or_create_collection(
            name=service.collection_name,
            embedding_function=service.embedding_fn,
        )
        if published_chunks:
            col.upsert(
                ids=[ch["chunk_id"] for ch in published_chunks],
                documents=[ch["text"] for ch in published_chunks],
                metadatas=[ch["metadata"] for ch in published_chunks],
            )
        dense_ms = (time.perf_counter() - dense_t0) * 1000.0

        bm25_t0 = time.perf_counter()
        bm25 = BM25OkapiIndex()
        bm25.build(published_chunks)
        bm25.save(service.bm25_index_path)
        bm25_ms = (time.perf_counter() - bm25_t0) * 1000.0

        return lifecycle_ms, dense_ms, bm25_ms, len(published_chunks), published_count

    @staticmethod
    def _build_request(item: EvaluationItem, mode: RetrievalMode) -> RetrievalRequest:
        overrides = dict(item.request_overrides or {})
        domains_raw = overrides.get("domains")
        domains = [MarketingDomain(d) for d in domains_raw] if domains_raw else []
        return RetrievalRequest(
            query=item.query,
            retrieval_mode=mode,
            domains=domains,
            is_simple_lookup=bool(overrides.get("is_simple_lookup", False)),
            available_data_fields=overrides.get("available_data_fields"),
            benchmark_context=dict(overrides.get("benchmark_context") or {}),
        )

    @staticmethod
    def _aggregate_ir(records: Sequence[QueryEvaluationRecord]) -> IRMetrics:
        ans = [r for r in records if r.expected_answerability == "answerable" and r.relevant_entity_ids]
        n_ans = len(ans)
        n_all = len(records)
        return IRMetrics(
            evaluated_queries=n_ans,
            precision_at_3=round(sum(r.precision_at_3 for r in ans) / n_ans, 6) if n_ans else 0.0,
            precision_at_5=round(sum(r.precision_at_5 for r in ans) / n_ans, 6) if n_ans else 0.0,
            recall_at_3=round(sum(r.recall_at_3 for r in ans) / n_ans, 6) if n_ans else 0.0,
            recall_at_5=round(sum(r.recall_at_5 for r in ans) / n_ans, 6) if n_ans else 0.0,
            mrr=round(sum(r.reciprocal_rank for r in ans) / n_ans, 6) if n_ans else 0.0,
            ndcg_at_5=round(sum(r.ndcg_at_5 for r in ans) / n_ans, 6) if n_ans else 0.0,
            knowledge_type_primary_accuracy=round(
                sum(1 for r in records if r.knowledge_type_primary_match) / n_all, 6
            ) if n_all else 0.0,
            knowledge_type_any_accuracy=round(
                sum(1 for r in records if r.knowledge_type_any_match) / n_all, 6
            ) if n_all else 0.0,
            domain_relevance_accuracy=round(
                sum(1 for r in records if r.domain_match) / n_all, 6
            ) if n_all else 0.0,
            hit_domain_alignment=round(sum(r.hit_domain_alignment for r in ans) / n_ans, 6) if n_ans else 0.0,
        )

    def _evaluate_track_a(
        self,
        items: Sequence[EvaluationItem],
        hybrid: HybridKnowledgeRetriever,
        mode: RetrievalMode,
    ) -> tuple[TrackModeResult, list[QueryEvaluationRecord]]:
        track_items = [it for it in items if it.evaluation_track in {"both", "corpus_only"}]
        records: list[QueryEvaluationRecord] = []
        latencies: list[float] = []

        # Warm-up
        if track_items:
            hybrid.retrieve(self._build_request(track_items[0], mode))

        for item in track_items:
            req = self._build_request(item, mode)
            t0 = time.perf_counter()
            resp = hybrid.retrieve(req)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)

            retrieved_entities = _dedupe_preserve_order([_hit_entity_id(h) for h in resp.results])
            rel_entities = _item_relevant_entities(item)
            grades = _item_relevance_grades(item)

            hit_dom_align = (
                sum(1 for h in resp.results if h.domain == item.expected_domain) / len(resp.results)
                if resp.results
                else 0.0
            )
            records.append(
                QueryEvaluationRecord(
                    query_id=item.query_id,
                    category=item.category,
                    language=item.language,
                    track="track_a",
                    retrieval_mode=mode,
                    expected_answerability=item.expected_answerability,
                    expected_knowledge_type=item.expected_knowledge_type,
                    expected_domain=item.expected_domain,
                    selected_knowledge_types=list(resp.retrieval_trace.selected_knowledge_types),
                    selected_domains=list(resp.retrieval_trace.selected_domains),
                    retrieved_entity_ids=retrieved_entities,
                    relevant_entity_ids=sorted(rel_entities),
                    precision_at_3=precision_at_k(retrieved_entities, rel_entities, 3),
                    precision_at_5=precision_at_k(retrieved_entities, rel_entities, 5),
                    recall_at_3=recall_at_k(retrieved_entities, rel_entities, 3),
                    recall_at_5=recall_at_k(retrieved_entities, rel_entities, 5),
                    reciprocal_rank=reciprocal_rank(retrieved_entities, rel_entities),
                    ndcg_at_5=ndcg_at_k(retrieved_entities, grades, 5),
                    hit_domain_alignment=round(hit_dom_align, 6),
                    latency_ms=round(elapsed_ms, 4),
                    warnings=list(resp.warnings),
                )
            )

        by_cat: dict[str, IRMetrics] = {}
        for cat in sorted({r.category for r in records}):
            by_cat[cat] = self._aggregate_ir([r for r in records if r.category == cat])
        by_kt: dict[str, IRMetrics] = {}
        for kt in sorted({r.expected_knowledge_type for r in records}):
            by_kt[kt] = self._aggregate_ir([r for r in records if r.expected_knowledge_type == kt])

        perf = PerformanceSnapshot(
            latency_p50_ms=percentile_ms(latencies, 50.0),
            latency_p95_ms=percentile_ms(latencies, 95.0),
            latency_mean_ms=round(sum(latencies) / len(latencies), 4) if latencies else 0.0,
            sample_count=len(latencies),
        )
        return (
            TrackModeResult(
                track="track_a",
                retrieval_mode=mode,
                ir_metrics=self._aggregate_ir(records),
                performance=perf,
                by_category=by_cat,
                by_knowledge_type=by_kt,
            ),
            records,
        )

    def _evaluate_track_b(
        self,
        items: Sequence[EvaluationItem],
        service: KnowledgeRAGService,
        mode: RetrievalMode,
    ) -> tuple[TrackModeResult, list[QueryEvaluationRecord]]:
        records: list[QueryEvaluationRecord] = []
        latencies: list[float] = []

        if items:
            service.query_grounded_with_trace(self._build_request(items[0], mode), rag_v2_enabled=True)

        for item in items:
            req = self._build_request(item, mode)
            t0 = time.perf_counter()
            grounded, trace_resp = service.query_grounded_with_trace(req, rag_v2_enabled=True)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)

            hits = trace_resp.results if trace_resp else []
            retrieved_entities = _dedupe_preserve_order([_hit_entity_id(h) for h in hits])
            rel_entities = _item_relevant_entities(item)
            grades = _item_relevance_grades(item)

            sel_types = list(trace_resp.retrieval_trace.selected_knowledge_types) if trace_resp else []
            sel_domains = list(trace_resp.retrieval_trace.selected_domains) if trace_resp else []
            kt_primary = bool(sel_types and sel_types[0] == item.expected_knowledge_type)
            kt_any = item.expected_knowledge_type in sel_types
            dom_match = item.expected_domain in sel_domains
            hit_dom_align = (
                sum(1 for h in hits if h.domain == item.expected_domain) / len(hits)
                if hits
                else 0.0
            )

            # Controlled probe_claims pass (outside latency measurement)
            probe_correct = probe_total = probe_exp_unsup = probe_det_unsup = 0
            if item.probe_claims:
                probe_ans, _ = service.query_grounded_with_trace(
                    req,
                    claims=[pc.text for pc in item.probe_claims],
                    rag_v2_enabled=True,
                )
                for pc, evaluated_claim in zip(item.probe_claims, probe_ans.claims):
                    probe_total += 1
                    if evaluated_claim.supported == pc.expected_supported:
                        probe_correct += 1
                    if not pc.expected_supported:
                        probe_exp_unsup += 1
                        if not evaluated_claim.supported:
                            probe_det_unsup += 1

            aligned_cits = 0
            for cit in grounded.citations:
                if cit.source_id == "knowledge_registry":
                    matched_hits = [h for h in hits if h.chunk_id == cit.chunk_id]
                    if any(h.knowledge_id in rel_entities for h in matched_hits):
                        aligned_cits += 1
                elif cit.source_id in rel_entities:
                    aligned_cits += 1

            supported_cnt = sum(1 for c in grounded.claims if c.supported)
            total_cnt = len(grounded.claims)
            actual_abstained = not bool(grounded.abstention.can_answer) if grounded.abstention else True
            abst_status = grounded.abstention.status.value if grounded.abstention else None

            records.append(
                QueryEvaluationRecord(
                    query_id=item.query_id,
                    category=item.category,
                    language=item.language,
                    track="track_b",
                    retrieval_mode=mode,
                    expected_answerability=item.expected_answerability,
                    expected_knowledge_type=item.expected_knowledge_type,
                    expected_domain=item.expected_domain,
                    selected_knowledge_types=sel_types,
                    selected_domains=sel_domains,
                    retrieved_entity_ids=retrieved_entities,
                    relevant_entity_ids=sorted(rel_entities),
                    precision_at_3=precision_at_k(retrieved_entities, rel_entities, 3),
                    precision_at_5=precision_at_k(retrieved_entities, rel_entities, 5),
                    recall_at_3=recall_at_k(retrieved_entities, rel_entities, 3),
                    recall_at_5=recall_at_k(retrieved_entities, rel_entities, 5),
                    reciprocal_rank=reciprocal_rank(retrieved_entities, rel_entities),
                    ndcg_at_5=ndcg_at_k(retrieved_entities, grades, 5),
                    knowledge_type_primary_match=kt_primary,
                    knowledge_type_any_match=kt_any,
                    domain_match=dom_match,
                    hit_domain_alignment=round(hit_dom_align, 6),
                    actual_abstained=actual_abstained,
                    abstention_status=abst_status,
                    valid_citations=len(grounded.citations),
                    invalid_citations=len(grounded.invalid_citations),
                    aligned_citations=aligned_cits,
                    total_claims=total_cnt,
                    supported_claims=supported_cnt,
                    unsupported_claims=len(grounded.unsupported_claims),
                    probe_correct=probe_correct,
                    probe_total=probe_total,
                    probe_expected_unsupported=probe_exp_unsup,
                    probe_detected_unsupported=probe_det_unsup,
                    latency_ms=round(elapsed_ms, 4),
                    warnings=list(trace_resp.warnings) if trace_resp else [],
                )
            )

        abst_preds = [(r.expected_answerability == "unanswerable", r.actual_abstained) for r in records]
        by_cat: dict[str, IRMetrics] = {}
        for cat in sorted({r.category for r in records}):
            by_cat[cat] = self._aggregate_ir([r for r in records if r.category == cat])
        by_kt: dict[str, IRMetrics] = {}
        for kt in sorted({r.expected_knowledge_type for r in records}):
            by_kt[kt] = self._aggregate_ir([r for r in records if r.expected_knowledge_type == kt])

        perf = PerformanceSnapshot(
            latency_p50_ms=percentile_ms(latencies, 50.0),
            latency_p95_ms=percentile_ms(latencies, 95.0),
            latency_mean_ms=round(sum(latencies) / len(latencies), 4) if latencies else 0.0,
            sample_count=len(latencies),
        )
        return (
            TrackModeResult(
                track="track_b",
                retrieval_mode=mode,
                ir_metrics=self._aggregate_ir(records),
                abstention_metrics=compute_abstention_metrics(abst_preds),
                grounding_metrics=compute_grounding_metrics(records),
                performance=perf,
                by_category=by_cat,
                by_knowledge_type=by_kt,
            ),
            records,
        )

    def run(
        self,
        *,
        work_dir: Path | None = None,
        modes: Sequence[RetrievalMode] = ("dense", "bm25", "hybrid"),
        items_override: Sequence[EvaluationItem] | None = None,
        skip_dataset_validation: bool = False,
    ) -> BenchmarkReport:
        dataset = self.load_dataset()
        if not skip_dataset_validation and items_override is None:
            val_errors = validate_dataset(
                dataset,
                corpus_root=self.corpus_root,
                knowledge_dir=self.knowledge_dir,
                raw_marketing_dir=self.raw_marketing_dir,
            )
            if val_errors:
                raise ValueError("Dataset validation failed:\n- " + "\n- ".join(val_errors))

        eval_items = list(items_override) if items_override is not None else list(dataset.items)
        embedding_fn = resolve_embedding_function(self.embedding_backend, offline_only=self.offline_only)

        temp_ctx = tempfile.TemporaryDirectory(prefix="rag_m4_eval_") if work_dir is None else None
        active_dir = Path(temp_ctx.name) if temp_ctx is not None else Path(work_dir)  # type: ignore[arg-type]
        service: KnowledgeRAGService | None = None

        try:
            kdir = active_dir / "knowledge_yaml"
            kdir.mkdir(parents=True, exist_ok=True)
            for folder in (self.knowledge_dir, self.corpus_root / "knowledge_yaml"):
                if folder.exists():
                    for yml in folder.glob("*.yaml"):
                        shutil.copy2(yml, kdir / yml.name)

            lifecycle_db = active_dir / "knowledge_lifecycle.db"
            chroma_dir = active_dir / "chromadb"
            bm25_path = chroma_dir / "bm25_index_v2.json"
            assert_isolated_paths(active_dir, lifecycle_db, chroma_dir, bm25_path)

            layer = MarketingDomainIntelligenceLayer(kdir)
            service = KnowledgeRAGService(
                lifecycle_db_path=lifecycle_db,
                chroma_db_path=chroma_dir,
                bm25_index_path=bm25_path,
                collection_name="marketing_knowledge_v2_eval",
                embedding_fn=embedding_fn,
                knowledge_layer=layer,
                retrieval_config=self.retrieval_config,
            )

            # Dedicated memory profiling pass for index build
            tracemalloc.start()
            lifecycle_ms, dense_ms, bm25_ms, chunk_count, pub_count = self._ingest_isolated_corpus(service)
            _, build_peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            chroma_bytes = _dir_size_bytes(chroma_dir)
            bm25_bytes = bm25_path.stat().st_size if bm25_path.exists() else 0
            lifecycle_bytes = lifecycle_db.stat().st_size if lifecycle_db.exists() else 0

            dense_ret = DenseChromaRetriever(
                db_path=chroma_dir,
                collection_name="marketing_knowledge_v2_eval",
                embedding_fn=embedding_fn,
            )
            bm25_ret = BM25OkapiIndex.load(bm25_path)
            hybrid_ret = HybridKnowledgeRetriever(
                dense_retriever=dense_ret,
                bm25_index=bm25_ret,
                config=self.retrieval_config,
            )

            all_results: list[TrackModeResult] = []
            all_records: list[QueryEvaluationRecord] = []

            for mode in modes:
                res_a, recs_a = self._evaluate_track_a(eval_items, hybrid_ret, mode)
                all_results.append(res_a)
                all_records.extend(recs_a)

                res_b, recs_b = self._evaluate_track_b(eval_items, service, mode)
                all_results.append(res_b)
                all_records.extend(recs_b)

            # Dedicated query memory footprint pass (hybrid mode over up to 10 items)
            tracemalloc.start()
            for sample_item in eval_items[:10]:
                service.query_grounded_with_trace(self._build_request(sample_item, "hybrid"), rag_v2_enabled=True)
            _, query_peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            footprint = IndexFootprint(
                lifecycle_ingest_time_ms=round(lifecycle_ms, 3),
                dense_index_time_ms=round(dense_ms, 3),
                bm25_index_time_ms=round(bm25_ms, 3),
                total_build_time_ms=round(lifecycle_ms + dense_ms + bm25_ms, 3),
                chroma_dir_bytes=chroma_bytes,
                bm25_json_bytes=bm25_bytes,
                lifecycle_db_bytes=lifecycle_bytes,
                total_index_bytes=chroma_bytes + bm25_bytes + lifecycle_bytes,
                build_peak_memory_kb=round(build_peak_bytes / 1024.0, 2),
                query_peak_memory_kb=round(query_peak_bytes / 1024.0, 2),
                indexed_chunk_count=chunk_count,
                published_source_count=pub_count,
            )

            return BenchmarkReport(
                dataset_version=dataset.dataset_version,
                total_dataset_items=len(eval_items),
                embedding_backend=self.embedding_backend,
                offline_only=self.offline_only,
                isolated_work_dir="<temporary-directory>" if work_dir is None else str(active_dir),
                index_footprint=footprint,
                results=all_results,
                query_records=all_records,
            )
        finally:
            if tracemalloc.is_tracing():
                tracemalloc.stop()
            try:
                chromadb.api.client.SharedSystemClient.clear_system_cache()
            except Exception:
                pass
            del service
            gc.collect()
            if temp_ctx is not None:
                try:
                    temp_ctx.cleanup()
                except OSError:
                    pass


def save_json_report(report: BenchmarkReport, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")


def render_markdown_report(report: BenchmarkReport) -> str:
    fp = report.index_footprint
    lines: list[str] = [
        "# Phase 2 — Milestone 4: RAG Evaluation Baseline Report",
        "",
        f"- **Generated At:** `{report.generated_at}`",
        f"- **Dataset Version:** `{report.dataset_version}` (`{report.total_dataset_items}` items)",
        f"- **Embedding Backend:** `{report.embedding_backend}` (`offline_only={report.offline_only}`)",
        f"- **Isolation:** `tmp_path` (`{report.isolated_work_dir}` — zero production writes)",
        "",
        "## 1. Index Build Time, Size & Memory Footprint (`tracemalloc`)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Published Sources / Indexed Chunks | {fp.published_source_count} sources / {fp.indexed_chunk_count} chunks |",
        f"| Lifecycle Ingest Time | {fp.lifecycle_ingest_time_ms:.2f} ms |",
        f"| Dense Chroma Index Time | {fp.dense_index_time_ms:.2f} ms |",
        f"| BM25 Build + Save Time | {fp.bm25_index_time_ms:.2f} ms |",
        f"| Total Build Time | {fp.total_build_time_ms:.2f} ms |",
        f"| ChromaDB Size | {fp.chroma_dir_bytes / 1024:.2f} KB ({fp.chroma_dir_bytes} B) |",
        f"| BM25 JSON Size | {fp.bm25_json_bytes / 1024:.2f} KB ({fp.bm25_json_bytes} B) |",
        f"| Lifecycle SQLite Size | {fp.lifecycle_db_bytes / 1024:.2f} KB ({fp.lifecycle_db_bytes} B) |",
        f"| Build Peak Memory (`tracemalloc`) | {fp.build_peak_memory_kb:.2f} KB |",
        f"| Query Peak Memory (`tracemalloc`) | {fp.query_peak_memory_kb:.2f} KB |",
        "",
        "## 2. Track A — Pure Corpus Retrieval (`HybridKnowledgeRetriever`)",
        "",
        "| Mode | Queries | P@3 | P@5 | R@3 | R@5 | MRR | NDCG@5 | P50 (ms) | P95 (ms) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in report.results:
        if r.track == "track_a":
            ir = r.ir_metrics
            p = r.performance
            lines.append(
                f"| `{r.retrieval_mode}` | {ir.evaluated_queries} | {ir.precision_at_3:.4f} | {ir.precision_at_5:.4f} | "
                f"{ir.recall_at_3:.4f} | {ir.recall_at_5:.4f} | {ir.mrr:.4f} | {ir.ndcg_at_5:.4f} | "
                f"{p.latency_p50_ms:.2f} | {p.latency_p95_ms:.2f} |"
            )

    lines.extend([
        "",
        "## 3. Track B — End-to-End Routed & Grounded Service (`KnowledgeRAGService`)",
        "",
        "| Mode | Ans. Q | P@3 | P@5 | R@3 | R@5 | MRR | NDCG@5 | KT Acc (1st/Any) | Domain Acc | P50 (ms) | P95 (ms) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    for r in report.results:
        if r.track == "track_b":
            ir = r.ir_metrics
            p = r.performance
            lines.append(
                f"| `{r.retrieval_mode}` | {ir.evaluated_queries} | {ir.precision_at_3:.4f} | {ir.precision_at_5:.4f} | "
                f"{ir.recall_at_3:.4f} | {ir.recall_at_5:.4f} | {ir.mrr:.4f} | {ir.ndcg_at_5:.4f} | "
                f"{ir.knowledge_type_primary_accuracy:.4f} / {ir.knowledge_type_any_accuracy:.4f} | "
                f"{ir.domain_relevance_accuracy:.4f} | {p.latency_p50_ms:.2f} | {p.latency_p95_ms:.2f} |"
            )

    lines.extend([
        "",
        "## 4. Grounding & Abstention Metrics (Track B)",
        "",
        "| Mode | Citation Acc | Source Align | Evid. Grounding | Unsup. Claim Rate | Probe Acc | Abst. Prec | Abst. Rec | Abst. F1 | False Abst. | Unsafe Ans. |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    for r in report.results:
        if r.track == "track_b" and r.grounding_metrics and r.abstention_metrics:
            g = r.grounding_metrics
            a = r.abstention_metrics
            lines.append(
                f"| `{r.retrieval_mode}` | {g.citation_accuracy:.4f} | {g.citation_source_alignment:.4f} | "
                f"{g.evidence_grounding:.4f} | {g.unsupported_claim_rate:.4f} | {g.probe_grounding_accuracy:.4f} | "
                f"{a.precision:.4f} | {a.recall:.4f} | {a.f1:.4f} | {a.false_abstention_rate:.4f} | {a.unsafe_answer_rate:.4f} |"
            )

    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run isolated Phase 2 Milestone 4 RAG evaluation benchmark.")
    parser.add_argument("--dataset", type=Path, default=PROJECT_ROOT / "benchmarks" / "rag" / "dataset.json")
    parser.add_argument("--output-json", type=Path, default=PROJECT_ROOT / "benchmarks" / "rag" / "results" / "baseline_v0.json")
    parser.add_argument("--output-md", type=Path, default=PROJECT_ROOT / "docs" / "PHASE_2_MILESTONE_4_BASELINE_REPORT.md")
    parser.add_argument("--embedding-backend", choices=["hash", "sentence_transformer", "onnx_minilm"], default="hash")
    parser.add_argument("--allow-network", action="store_true", help="Disable strict offline-only guard (default: strict offline).")
    args = parser.parse_args(argv)

    runner = RAGEvaluationRunner(
        dataset_path=args.dataset,
        embedding_backend=args.embedding_backend,
        offline_only=not args.allow_network,
    )
    report = runner.run()
    save_json_report(report, args.output_json)
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(render_markdown_report(report), encoding="utf-8")
    print(f"Benchmark complete: {args.output_json} & {args.output_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
