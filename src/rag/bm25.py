from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from src.config import DATA_DIR
from src.rag.schemas import KnowledgeChunk, RetrievalHit, utc_now_iso

BM25_SCHEMA_VERSION = "1.0.0"
BM25_INDEX_VERSION = "2.0.0"
TOKENIZER_VERSION = "vi_en_dual_v1"
DEFAULT_BM25_INDEX_PATH = DATA_DIR / "chromadb" / "bm25_index_v2.json"

_TOKEN_RE = re.compile(r"[^\W_]+(?:[-'][^\W_]+)*", re.UNICODE)


class BM25IndexCorruptionError(ValueError):
    """Raised when a persisted BM25 index fails schema or integrity validation."""


class DualTokenizer:
    """
    Vietnamese + English dual-channel tokenizer.
    Channel 1 preserves Unicode & Vietnamese diacritics;
    Channel 2 strips diacritics and maps đ/Đ -> d for accent-insensitive matching.
    Original document text is never mutated.
    """

    @staticmethod
    def _strip_accents(text: str) -> str:
        replaced = text.replace("đ", "d").replace("Đ", "D")
        nfd = unicodedata.normalize("NFD", replaced)
        return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")

    @classmethod
    def tokenize_original(cls, text: str) -> list[str]:
        nfc = unicodedata.normalize("NFC", text or "").lower()
        return _TOKEN_RE.findall(nfc)

    @classmethod
    def tokenize_normalized(cls, text: str) -> list[str]:
        stripped = cls._strip_accents(unicodedata.normalize("NFC", text or "")).lower()
        return _TOKEN_RE.findall(stripped)

    @classmethod
    def tokenize_dual(cls, text: str) -> tuple[list[str], list[str]]:
        orig = cls.tokenize_original(text)
        norm = [cls._strip_accents(tok).lower() for tok in orig]
        return orig, norm


def matches_metadata_filters(metadata: dict[str, Any], filters: dict[str, Any] | None) -> bool:
    """Evaluate unified metadata filter semantics ($in, $ne, $nin, list, scalar)."""
    if not filters:
        return True
    for key, condition in filters.items():
        if key == "$and" and isinstance(condition, list):
            if not all(matches_metadata_filters(metadata, sub) for sub in condition if isinstance(sub, dict)):
                return False
            continue
        actual = metadata.get(key)
        if isinstance(condition, dict):
            if "$in" in condition and actual not in condition["$in"]:
                return False
            if "$nin" in condition and actual in condition["$nin"]:
                return False
            if "$ne" in condition and actual == condition["$ne"]:
                return False
            if "$eq" in condition and actual != condition["$eq"]:
                return False
        elif isinstance(condition, (list, tuple, set)):
            if actual not in condition:
                return False
        else:
            if actual != condition:
                return False
    return True


def _normalize_doc_entry(doc: KnowledgeChunk | dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    if isinstance(doc, KnowledgeChunk):
        meta = doc.provenance.to_chroma_metadata()
        return doc.chunk_id, doc.text, meta
    if isinstance(doc, dict):
        doc_id = str(doc.get("chunk_id") or doc.get("document_id") or doc.get("id") or "").strip()
        text = str(doc.get("text") if doc.get("text") is not None else (doc.get("content") or ""))
        meta = dict(doc.get("metadata") or {})
        if not doc_id:
            raise ValueError("Document entry must include 'chunk_id', 'document_id', or 'id'.")
        meta.setdefault("chunk_id", doc_id)
        return doc_id, text, meta
    raise TypeError(f"Unsupported document type for BM25 indexing: {type(doc)!r}")


class BM25OkapiIndex:
    """Pure-Python BM25Okapi engine with dual Vietnamese/English tokenization and atomic JSON persistence."""

    def __init__(self, *, k1: float = 1.5, b: float = 0.75) -> None:
        if k1 <= 0 or b < 0 or b > 1:
            raise ValueError("BM25 parameters must satisfy k1 > 0 and 0 <= b <= 1.")
        self.k1 = float(k1)
        self.b = float(b)
        self.created_at = utc_now_iso()
        self.updated_at = self.created_at
        self.documents: dict[str, dict[str, Any]] = {}
        self.document_ids: list[str] = []
        self.document_lengths: list[int] = []
        self.average_document_length: float = 0.0
        self.term_frequencies: list[dict[str, int]] = []
        self.norm_term_frequencies: list[dict[str, int]] = []
        self.document_frequencies: dict[str, int] = {}
        self.norm_document_frequencies: dict[str, int] = {}
        self.idf_values: dict[str, float] = {}
        self.norm_idf_values: dict[str, float] = {}
        self.corpus_fingerprint: str = self._compute_fingerprint([])

    @staticmethod
    def _compute_fingerprint(entries: Iterable[tuple[str, str, dict[str, Any]]]) -> str:
        digest = hashlib.sha256()
        for doc_id, text, meta in sorted(entries, key=lambda item: item[0]):
            digest.update(doc_id.encode("utf-8"))
            digest.update(b"\x00")
            digest.update(text.encode("utf-8"))
            digest.update(b"\x00")
            digest.update(json.dumps(meta, sort_keys=True, ensure_ascii=False).encode("utf-8"))
            digest.update(b"\n")
        return digest.hexdigest()

    def count(self) -> int:
        return len(self.document_ids)

    def _recompute_index(self) -> None:
        ordered_ids = sorted(self.documents.keys())
        self.document_ids = ordered_ids
        n_docs = len(ordered_ids)
        self.document_lengths = []
        self.term_frequencies = []
        self.norm_term_frequencies = []
        df_orig: Counter[str] = Counter()
        df_norm: Counter[str] = Counter()

        fp_entries: list[tuple[str, str, dict[str, Any]]] = []
        for doc_id in ordered_ids:
            entry = self.documents[doc_id]
            text = entry["text"]
            meta = entry["metadata"]
            fp_entries.append((doc_id, text, meta))
            orig_tokens, norm_tokens = DualTokenizer.tokenize_dual(text)
            self.document_lengths.append(len(orig_tokens))
            tf_o = dict(Counter(orig_tokens))
            tf_n = dict(Counter(norm_tokens))
            self.term_frequencies.append(tf_o)
            self.norm_term_frequencies.append(tf_n)
            for term in tf_o:
                df_orig[term] += 1
            for term in tf_n:
                df_norm[term] += 1

        self.document_frequencies = dict(df_orig)
        self.norm_document_frequencies = dict(df_norm)
        self.average_document_length = (sum(self.document_lengths) / n_docs) if n_docs > 0 else 0.0
        self.idf_values = {
            term: math.log(((n_docs - df + 0.5) / (df + 0.5)) + 1.0)
            for term, df in df_orig.items()
        }
        self.norm_idf_values = {
            term: math.log(((n_docs - df + 0.5) / (df + 0.5)) + 1.0)
            for term, df in df_norm.items()
        }
        self.corpus_fingerprint = self._compute_fingerprint(fp_entries)
        self.updated_at = utc_now_iso()

    def build(self, documents: Iterable[KnowledgeChunk | dict[str, Any]]) -> "BM25OkapiIndex":
        self.documents = {}
        for doc in documents:
            doc_id, text, meta = _normalize_doc_entry(doc)
            self.documents[doc_id] = {"text": text, "metadata": meta}
        self._recompute_index()
        return self

    def add_documents(self, documents: Iterable[KnowledgeChunk | dict[str, Any]]) -> "BM25OkapiIndex":
        for doc in documents:
            doc_id, text, meta = _normalize_doc_entry(doc)
            self.documents[doc_id] = {"text": text, "metadata": meta}
        self._recompute_index()
        return self

    def remove_documents(self, document_ids: Iterable[str]) -> "BM25OkapiIndex":
        for doc_id in document_ids:
            self.documents.pop(doc_id, None)
        self._recompute_index()
        return self

    def rebuild(self) -> "BM25OkapiIndex":
        self._recompute_index()
        return self

    def _score_term(self, tf: int, idf: float, doc_len: int) -> float:
        if tf <= 0 or idf <= 0.0 or doc_len <= 0 or self.average_document_length <= 0.0:
            return 0.0
        norm_len = 1.0 - self.b + self.b * (doc_len / self.average_document_length)
        denom = tf + self.k1 * norm_len
        return idf * ((tf * (self.k1 + 1.0)) / denom) if denom > 0 else 0.0

    def search(
        self,
        query: str,
        *,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> list[RetrievalHit]:
        if not query or not query.strip() or not self.document_ids or top_k <= 0:
            return []

        q_orig, q_norm = DualTokenizer.tokenize_dual(query)
        if not q_orig:
            return []

        query_pairs = list(zip(q_orig, q_norm))
        scored: list[tuple[float, str]] = []

        for idx, doc_id in enumerate(self.document_ids):
            meta = self.documents[doc_id]["metadata"]
            if not matches_metadata_filters(meta, filters):
                continue
            doc_len = self.document_lengths[idx]
            if doc_len <= 0:
                continue

            tf_o = self.term_frequencies[idx]
            tf_n = self.norm_term_frequencies[idx]
            total_score = 0.0

            # Combine original & accent-normalized channels with max() per token to avoid score doubling.
            for tok_o, tok_n in query_pairs:
                exact_score = self._score_term(tf_o.get(tok_o, 0), self.idf_values.get(tok_o, 0.0), doc_len)
                norm_score = 0.95 * self._score_term(
                    tf_n.get(tok_n, 0), self.norm_idf_values.get(tok_n, 0.0), doc_len
                )
                tok_score = max(exact_score, norm_score)
                if tok_score > 0.0 and any(c.isalpha() for c in tok_n) and any(c.isdigit() for c in tok_n):
                    tok_score *= 4.0 if len(tok_n) >= 6 else 1.6
                total_score += tok_score

            if total_score > 0.0:
                scored.append((total_score, doc_id))

        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        hits: list[RetrievalHit] = []
        for rank, (score, doc_id) in enumerate(scored[:top_k], start=1):
            entry = self.documents[doc_id]
            meta = entry["metadata"]
            hits.append(
                RetrievalHit(
                    document_id=doc_id,
                    knowledge_id=meta.get("knowledge_id"),
                    source_id=meta.get("source_id"),
                    chunk_id=str(meta.get("chunk_id") or doc_id),
                    knowledge_type=meta.get("knowledge_type"),
                    domain=meta.get("domain"),
                    category=meta.get("category"),
                    content=entry["text"],
                    metadata=dict(meta),
                    bm25_rank=rank,
                    bm25_score=round(score, 6),
                    final_rank=rank,
                    retrieval_method="bm25",
                    verification_status=meta.get("verification_status"),
                    reliability_level=meta.get("reliability_level"),
                )
            )
        return hits

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema_version": BM25_SCHEMA_VERSION,
            "index_version": BM25_INDEX_VERSION,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "tokenizer_version": TOKENIZER_VERSION,
            "k1": self.k1,
            "b": self.b,
            "corpus_fingerprint": self.corpus_fingerprint,
            "document_count": len(self.document_ids),
            "document_ids": self.document_ids,
            "document_lengths": self.document_lengths,
            "average_document_length": self.average_document_length,
            "term_frequencies": self.term_frequencies,
            "document_frequencies": self.document_frequencies,
            "idf_values": self.idf_values,
            "norm_term_frequencies": self.norm_term_frequencies,
            "norm_document_frequencies": self.norm_document_frequencies,
            "norm_idf_values": self.norm_idf_values,
            "documents": self.documents,
        }

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = self.to_payload()
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        # Validate JSON parseability before replacing target
        json.loads(serialized)

        fd, tmp_name = tempfile.mkstemp(prefix=".bm25_tmp_", suffix=".json", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
        return target

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "BM25OkapiIndex":
        required_keys = {
            "schema_version",
            "index_version",
            "created_at",
            "updated_at",
            "tokenizer_version",
            "corpus_fingerprint",
            "document_count",
            "document_ids",
            "document_lengths",
            "average_document_length",
            "term_frequencies",
            "document_frequencies",
            "idf_values",
            "documents",
        }
        missing = required_keys - set(payload.keys())
        if missing:
            raise BM25IndexCorruptionError(f"BM25 index missing required metadata keys: {sorted(missing)}")
        if payload["schema_version"] != BM25_SCHEMA_VERSION:
            raise BM25IndexCorruptionError(f"Unsupported BM25 schema_version: {payload['schema_version']}")

        doc_ids = payload["document_ids"]
        doc_count = payload["document_count"]
        documents = payload["documents"]
        if not isinstance(doc_ids, list) or not isinstance(documents, dict) or len(doc_ids) != doc_count:
            raise BM25IndexCorruptionError("BM25 document_count does not match document_ids length.")
        if len(payload["document_lengths"]) != doc_count or len(payload["term_frequencies"]) != doc_count:
            raise BM25IndexCorruptionError("BM25 document_lengths/term_frequencies array length mismatch.")

        fp_entries: list[tuple[str, str, dict[str, Any]]] = []
        for doc_id in doc_ids:
            entry = documents.get(doc_id)
            if not isinstance(entry, dict) or "text" not in entry or "metadata" not in entry:
                raise BM25IndexCorruptionError(f"Corrupted document payload for '{doc_id}'.")
            fp_entries.append((doc_id, entry["text"], entry["metadata"]))

        expected_fp = cls._compute_fingerprint(fp_entries)
        if expected_fp != payload["corpus_fingerprint"]:
            raise BM25IndexCorruptionError("BM25 corpus_fingerprint integrity check failed.")

        instance = cls(k1=float(payload.get("k1", 1.5)), b=float(payload.get("b", 0.75)))
        instance.created_at = str(payload["created_at"])
        instance.updated_at = str(payload["updated_at"])
        instance.documents = documents
        instance.document_ids = list(doc_ids)
        instance.document_lengths = list(payload["document_lengths"])
        instance.average_document_length = float(payload["average_document_length"])
        instance.term_frequencies = list(payload["term_frequencies"])
        instance.document_frequencies = dict(payload["document_frequencies"])
        instance.idf_values = dict(payload["idf_values"])
        instance.norm_term_frequencies = list(payload.get("norm_term_frequencies") or [])
        instance.norm_document_frequencies = dict(payload.get("norm_document_frequencies") or {})
        instance.norm_idf_values = dict(payload.get("norm_idf_values") or {})
        instance.corpus_fingerprint = expected_fp
        if len(instance.norm_term_frequencies) != doc_count:
            instance._recompute_index()
        return instance

    @classmethod
    def load(cls, path: str | Path) -> "BM25OkapiIndex":
        target = Path(path)
        if not target.exists():
            raise FileNotFoundError(f"BM25 index file not found: '{target}'")
        try:
            raw = target.read_text(encoding="utf-8")
            payload = json.loads(raw)
        except Exception as exc:
            raise BM25IndexCorruptionError(f"Failed to parse BM25 JSON index '{target.name}': {exc}") from exc
        if not isinstance(payload, dict):
            raise BM25IndexCorruptionError("BM25 index root must be a JSON object.")
        return cls.from_payload(payload)
