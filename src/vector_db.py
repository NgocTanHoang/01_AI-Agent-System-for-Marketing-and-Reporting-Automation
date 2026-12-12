"""
Knowledge Base Vector DB — Lưu trữ và truy vấn Brand Guidelines bằng ChromaDB.
Separate from ReportHistoryDB (few-shot RAG for reports).

Architecture:
  ┌──────────────────────────────────────────────────┐
  │  ChromaDB (data/chromadb/)                       │
  │  ├── Collection: good_reports  (báo cáo tốt)    │
  │  └── Collection: brand_knowledge (brand guides)  │
  └──────────────────────────────────────────────────┘
"""
import json
import os
import hashlib
import logging
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, List, Optional

import chromadb
from chromadb.utils import embedding_functions

logger = logging.getLogger("vector_db")


class SimpleHashEmbeddingFunction:
    """Deterministic local embedding fallback when sentence-transformers is unavailable."""

    def __init__(self, dimensions: int = 128) -> None:
        self.dimensions = dimensions

    @staticmethod
    def name() -> str:
        return "simple_hash"

    def get_config(self) -> dict[str, int]:
        return {"dimensions": self.dimensions}

    @staticmethod
    def build_from_config(config: dict[str, int]) -> "SimpleHashEmbeddingFunction":
        return SimpleHashEmbeddingFunction(dimensions=config["dimensions"])

    @staticmethod
    def is_legacy() -> bool:
        return False

    @staticmethod
    def default_space() -> str:
        return "l2"

    @staticmethod
    def supported_spaces() -> list[str]:
        return ["l2", "cosine", "ip"]

    def embed_query(self, input: list[str]) -> list[list[float]]:
        return self(input)

    def __call__(self, input: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in input:
            bucket = [0.0] * self.dimensions
            for token in re.findall(r"\w+", (text or "").lower()):
                index = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16) % self.dimensions
                bucket[index] += 1.0
            norm = sum(value * value for value in bucket) ** 0.5 or 1.0
            vectors.append([value / norm for value in bucket])
        return vectors


if hasattr(embedding_functions, "register_embedding_function"):
    embedding_functions.register_embedding_function(SimpleHashEmbeddingFunction)


CHANNEL_KEYWORDS = {
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "instagram": "Instagram",
    "youtube": "YouTube",
    "threads": "Threads",
    "x ": "X",
    "twitter": "X",
}

PRODUCT_LINE_KEYWORDS = {
    "find x": "Find X",
    "reno": "Reno",
    "galaxy s": "Galaxy S",
    "galaxy a": "Galaxy A",
    "galaxy z": "Galaxy Z",
    "iphone": "iPhone",
    "pixel": "Pixel",
    "redmi": "Redmi",
    "poco": "POCO",
    "mi ": "Mi",
    "x200": "Vivo X",
    "v50": "Vivo V",
    "nothing": "Nothing Phone",
    "phone 3a": "Nothing Phone",
    "phone 4": "Nothing Phone",
}

TONE_OF_VOICE_KEYWORDS = {
    "đẳng cấp": "premium",
    "cao cấp": "premium",
    "sang trọng": "premium",
    "luxury": "premium",
    "gen z": "youthful",
    "trẻ trung": "youthful",
    "bắt trend": "youthful",
    "creator": "creator",
    "sáng tạo": "creator",
    "video": "creator",
    "doanh nhân": "professional",
    "chuyên gia": "professional",
    "hiệu suất": "professional",
    "thực tế": "practical",
    "giá trị": "practical",
    "bền bỉ": "practical",
}


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.lower()).strip()


def _detect_primary_tag(text: str, mapping: dict[str, str], default: str = "general") -> str:
    normalized = _normalize_text(text)
    for keyword, label in mapping.items():
        if keyword in normalized:
            return label
    return default


def get_vector_collection_counts(
    db_path: Optional[str] = None,
    *,
    collection_names: tuple[str, ...] = ("brand_knowledge", "good_reports"),
) -> dict[str, int | None]:
    from src.config import DATA_DIR

    store = (Path(db_path) if db_path else DATA_DIR / "chromadb") / "chroma.sqlite3"
    counts: dict[str, int | None] = dict.fromkeys(collection_names)
    if not store.is_file():
        return counts
    try:
        with closing(sqlite3.connect(f"{store.resolve().as_uri()}?mode=ro", uri=True, timeout=1)) as conn:
            placeholders = ", ".join("?" for _ in collection_names)
            rows = conn.execute(
                "SELECT c.name, COUNT(e.id) FROM collections c "
                "LEFT JOIN segments s ON s.collection = c.id "
                "LEFT JOIN embeddings e ON e.segment_id = s.id "
                f"WHERE c.name IN ({placeholders}) GROUP BY c.name",
                collection_names,
            )
            counts.update(rows.fetchall())
    except (OSError, sqlite3.Error):
        pass
    return counts


# ---------------------------------------------------------------------------
# 1. BRAND KNOWLEDGE BASE — Vector DB cho Brand Guidelines
# ---------------------------------------------------------------------------

class BrandKnowledgeDB:
    """
    Lưu trữ và truy vấn nội dung từ các file Brand Guidelines (.txt)
    trong data/raw/marketing_content/ bằng ChromaDB + sentence-transformers.

    Chunking strategy: Split theo đoạn văn (double newline),
    fallback split theo 500 ký tự nếu đoạn quá dài.
    """

    CHUNK_SIZE = 500
    CHUNK_OVERLAP = 50

    def __init__(
        self,
        db_path: Optional[str] = None,
        content_dir: Optional[str] = None,
        embedding_fn: Any | None = None,
    ):
        from src.config import DATA_DIR, RAW_DATA_DIR

        self._db_path = db_path or str(DATA_DIR / "chromadb")
        self._content_dir = content_dir or str(RAW_DATA_DIR / "marketing_content")
        os.makedirs(self._db_path, exist_ok=True)
        self._manifest_path = Path(self._db_path) / "brand_knowledge_manifest.json"
        self._client = None
        self._collection = None
        self._fallback_chunks: list[dict[str, Any]] = []

        try:
            self._client = chromadb.PersistentClient(path=self._db_path)
            self._embedding_fn = embedding_fn or self._resolve_embedding_function()
            self._collection = self._client.get_or_create_collection(
                name="brand_knowledge",
                embedding_function=self._embedding_fn,
            )
        except BaseException as exc:
            logger.warning("ChromaDB unavailable, using fallback text retrieval: %s", exc)
            self._embedding_fn = None

    @staticmethod
    def _build_chunk_metadata(source_file: str, chunk: str, chunk_index: int, total_chunks: int) -> dict[str, Any]:
        searchable_text = f"{source_file}\n{chunk}"
        return {
            "source_file": source_file,
            "chunk_index": chunk_index,
            "total_chunks": total_chunks,
            "channel": _detect_primary_tag(searchable_text, CHANNEL_KEYWORDS),
            "product_line": _detect_primary_tag(searchable_text, PRODUCT_LINE_KEYWORDS),
            "tone_of_voice": _detect_primary_tag(searchable_text, TONE_OF_VOICE_KEYWORDS),
        }

    @staticmethod
    def _resolve_embedding_function() -> Any:
        try:
            return embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name="all-MiniLM-L6-v2"
            )
        except Exception as exc:
            logger.warning("Falling back to deterministic local embeddings: %s", exc)
            return SimpleHashEmbeddingFunction()

    def _build_source_manifest(self) -> dict[str, str]:
        content_path = Path(self._content_dir)
        manifest: dict[str, str] = {}
        if not content_path.exists():
            return manifest

        files = sorted(f for ext in ("*.txt", "*.md") for f in content_path.glob(ext))
        for file_path in files:
            manifest[file_path.name] = hashlib.md5(file_path.read_bytes()).hexdigest()
        return manifest

    def _stored_source_manifest(self) -> dict[str, str]:
        if not self._manifest_path.exists():
            return {}
        try:
            return json.loads(self._manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def ensure_brand_knowledge_fresh(self) -> bool:
        current_manifest = self._build_source_manifest()
        stored_manifest = self._stored_source_manifest()
        if current_manifest == stored_manifest and self.count() > 0:
            return False

        self.index_brand_files(force_reindex=True)
        self._manifest_path.write_text(
            json.dumps(current_manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return True

    def _score_text_match(self, query: str, text: str) -> float:
        query_terms = set(re.findall(r"\w+", (query or "").lower()))
        text_terms = set(re.findall(r"\w+", (text or "").lower()))
        if not query_terms or not text_terms:
            return 0.0
        return len(query_terms & text_terms) / max(len(query_terms), 1)

    def _fallback_search(
        self,
        query: str,
        n_results: int = 3,
        score_threshold: float = 0.1,
        where: dict[str, Any] | None = None,
    ) -> str:
        candidates = self._fallback_chunks
        if where:
            candidates = [
                item
                for item in candidates
                if all(item["metadata"].get(key) == value for key, value in where.items())
            ]

        ranked: list[tuple[float, dict[str, Any]]] = []
        for item in candidates:
            relevance = self._score_text_match(query, item["document"])
            if relevance >= score_threshold:
                ranked.append((relevance, item))

        ranked.sort(key=lambda pair: pair[0], reverse=True)
        kept = ranked[: min(n_results, 3)]
        if not kept:
            return f"Không tìm thấy evidence đủ liên quan đến: '{query}'"

        formatted_chunks = []
        for index, (relevance, item) in enumerate(kept, start=1):
            source = item["metadata"].get("source_file", "unknown")
            formatted_chunks.append(
                f"--- Kết quả #{index} (Nguồn: {source}, Relevance: {round(relevance, 3)}) ---\n{item['document']}"
            )
        return "\n\n".join(formatted_chunks)

    # --- Chunking ---

    @staticmethod
    def _chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
        """
        Split text thành chunks nhỏ hơn cho embedding.
        Ưu tiên split theo đoạn văn (\\n\\n), fallback sliding window.
        """
        # Thử split theo đoạn văn trước
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

        chunks = []
        for para in paragraphs:
            if len(para) <= chunk_size:
                chunks.append(para)
            else:
                # Sliding window cho đoạn văn quá dài
                start = 0
                while start < len(para):
                    end = min(start + chunk_size, len(para))
                    chunks.append(para[start:end])
                    start += chunk_size - overlap
        # Safety guardrail: Ensure no empty or ultra-short slices are passed to the vector index client
        valid_chunks = [c.strip() for c in chunks if len(c.strip()) > 20]
        return valid_chunks

    # --- Indexing ---

    def index_brand_files(self, force_reindex: bool = False) -> dict:
        """
        Đọc tất cả file .txt trong content_dir, chunk, và index vào ChromaDB.
        Returns dict: {filename: n_chunks_indexed}.
        """
        content_path = Path(self._content_dir)
        if not content_path.exists():
            logger.warning("Không tìm thấy thư mục marketing_content: %s", content_path)
            return {}

        content_files = sorted(f for ext in ("*.txt", "*.md") for f in content_path.glob(ext))
        if not content_files:
            logger.warning("Không có file .txt hoặc .md nào trong %s", content_path)
            return {}

        result = {}
        fallback_chunks: list[dict[str, Any]] = []
        for fpath in content_files:
            try:
                content = fpath.read_text(encoding="utf-8")
                if not content.strip():
                    continue

                chunks = self._chunk_text(content, self.CHUNK_SIZE, self.CHUNK_OVERLAP)
                if not chunks:
                    continue

                # Tạo deterministic IDs để tránh duplicate khi re-index
                ids = []
                metadatas = []
                for i, chunk in enumerate(chunks):
                    chunk_hash = hashlib.md5(
                        f"{fpath.name}::{i}::{chunk[:100]}".encode()
                    ).hexdigest()[:12]
                    doc_id = f"{fpath.stem}_{i}_{chunk_hash}"
                    ids.append(doc_id)
                    metadata = self._build_chunk_metadata(fpath.name, chunk, i, len(chunks))
                    metadatas.append(metadata)
                    fallback_chunks.append({"id": doc_id, "document": chunk, "metadata": metadata})

                # Kiểm tra xem đã index chưa (skip nếu không force)
                if self._collection is not None and not force_reindex:
                    existing = self._collection.get(ids=ids[:1])
                    if existing and existing["ids"]:
                        logger.info("⏭️  Đã index rồi (skip): %s", fpath.name)
                        result[fpath.name] = 0
                        continue

                # Upsert (idempotent — an toàn khi chạy lại)
                if self._collection is not None:
                    self._collection.upsert(
                        documents=chunks,
                        metadatas=metadatas,
                        ids=ids,
                    )
                result[fpath.name] = len(chunks)
                logger.info("✅ Đã index %d chunks từ: %s", len(chunks), fpath.name)

            except Exception as e:
                logger.error("❌ Lỗi index file %s: %s", fpath.name, e)
                result[fpath.name] = -1

        self._fallback_chunks = fallback_chunks
        self._manifest_path.write_text(
            json.dumps(self._build_source_manifest(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return result

    # --- Querying ---

    def search(
        self,
        query: str,
        n_results: int = 3,
        score_threshold: float = 0.45,
        where: dict[str, Any] | None = None,
    ) -> str:
        """
        Semantic search trong brand knowledge base.
        Trả về formatted string để Agent đọc được.
        """
        if self.count() == 0:
            return "⚠️ Brand Knowledge Base chưa được khởi tạo. Không có dữ liệu để tìm kiếm."

        if self._collection is None:
            return self._fallback_search(
                query,
                n_results=n_results,
                score_threshold=max(score_threshold, 0.1),
                where=where,
            )

        n = min(n_results, self._collection.count(), 3)
        query_kwargs: dict[str, Any] = {
            "query_texts": [query],
            "n_results": n,
        }
        if where:
            if len(where) == 1:
                query_kwargs["where"] = where
            else:
                query_kwargs["where"] = {"$and": [{key: value} for key, value in where.items()]}
        results = self._collection.query(**query_kwargs)

        if not results or not results["documents"] or not results["documents"][0]:
            return f"Không tìm thấy nội dung liên quan đến: '{query}'"

        formatted_chunks = []
        docs = results["documents"][0]
        metas = results["metadatas"][0] if results.get("metadatas") else [{}] * len(docs)
        distances = results["distances"][0] if results.get("distances") else [0.0] * len(docs)

        kept = []
        for doc, meta, dist in zip(docs, metas, distances):
            source = meta.get("source_file", "unknown")
            relevance = round(1.0 - dist, 3) if dist < 1 else round(1.0 / (1 + dist), 3)
            if relevance < score_threshold:
                continue
            kept.append((doc, source, relevance))

        if not kept:
            return f"Không tìm thấy evidence đủ liên quan đến: '{query}'"

        for i, (doc, source, relevance) in enumerate(kept, start=1):
            formatted_chunks.append(
                f"--- Kết quả #{i} (Nguồn: {source}, Relevance: {relevance}) ---\n{doc}"
            )

        return "\n\n".join(formatted_chunks)

    def count(self) -> int:
        if self._collection is not None:
            return self._collection.count()
        return len(self._fallback_chunks)

    def collection_status(self) -> dict[str, Any]:
        return {
            "path": self._db_path,
            "collection_name": "brand_knowledge",
            "count": self.count(),
            "content_dir": self._content_dir,
        }


# ---------------------------------------------------------------------------
# 2. REPORT HISTORY DB — Vector DB cho few-shot RAG (giữ nguyên logic cũ)
# ---------------------------------------------------------------------------

class ReportHistoryDB:
    """Lưu trữ báo cáo được đánh giá tốt để làm few-shot examples."""

    def __init__(self, db_path: Optional[str] = None, embedding_fn: Any | None = None):
        from src.config import DATA_DIR
        db_path = db_path or str(DATA_DIR / "chromadb")
        os.makedirs(db_path, exist_ok=True)

        self.client = chromadb.PersistentClient(path=db_path)
        self.embedding_fn = embedding_fn or BrandKnowledgeDB._resolve_embedding_function()
        self.collection = self.client.get_or_create_collection(
            name="good_reports",
            embedding_function=self.embedding_fn,
        )

    def add_report(self, report_id: str, content: str, topic: str, metadata: dict = None):
        """Lưu báo cáo được đánh giá tốt vào Vector DB."""
        if metadata is None:
            metadata = {}
        metadata["topic"] = topic
        self.collection.add(
            documents=[content],
            metadatas=[metadata],
            ids=[report_id],
        )

    def get_similar_reports(self, query: str, n_results: int = 3):
        """Query top n_results báo cáo tốt nhất làm few-shot examples."""
        if self.collection.count() == 0:
            return []

        results = self.collection.query(
            query_texts=[query],
            n_results=min(n_results, self.collection.count()),
        )

        if results and results["documents"]:
            return results["documents"][0]
        return []
