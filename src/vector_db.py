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
import os
import hashlib
import logging
import re
from pathlib import Path
from typing import Any, List, Optional

import chromadb
from chromadb.utils import embedding_functions

logger = logging.getLogger("vector_db")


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


def get_vector_collection_counts(db_path: Optional[str] = None) -> dict[str, int | None]:
    from src.config import PROJECT_ROOT

    target_path = db_path or str(PROJECT_ROOT / "data" / "chromadb")
    client = chromadb.PersistentClient(path=target_path)
    counts: dict[str, int | None] = {}
    for collection_name in ("brand_knowledge", "good_reports"):
        try:
            counts[collection_name] = client.get_collection(name=collection_name).count()
        except Exception:
            counts[collection_name] = None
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
        from src.config import PROJECT_ROOT, RAW_DATA_DIR

        self._db_path = db_path or str(PROJECT_ROOT / "data" / "chromadb")
        self._content_dir = content_dir or str(RAW_DATA_DIR / "marketing_content")
        os.makedirs(self._db_path, exist_ok=True)

        self._client = chromadb.PersistentClient(path=self._db_path)
        self._embedding_fn = embedding_fn or embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )
        self._collection = self._client.get_or_create_collection(
            name="brand_knowledge",
            embedding_function=self._embedding_fn,
        )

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
        return chunks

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

        txt_files = sorted(content_path.glob("*.txt"))
        if not txt_files:
            logger.warning("Không có file .txt nào trong %s", content_path)
            return {}

        result = {}
        for fpath in txt_files:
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
                    metadatas.append(self._build_chunk_metadata(fpath.name, chunk, i, len(chunks)))

                # Kiểm tra xem đã index chưa (skip nếu không force)
                if not force_reindex:
                    existing = self._collection.get(ids=ids[:1])
                    if existing and existing["ids"]:
                        logger.info("⏭️  Đã index rồi (skip): %s", fpath.name)
                        result[fpath.name] = 0
                        continue

                # Upsert (idempotent — an toàn khi chạy lại)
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
        if self._collection.count() == 0:
            return "⚠️ Brand Knowledge Base chưa được khởi tạo. Không có dữ liệu để tìm kiếm."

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
        return self._collection.count()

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
        from src.config import PROJECT_ROOT
        db_path = db_path or str(PROJECT_ROOT / "data" / "chromadb")
        os.makedirs(db_path, exist_ok=True)

        self.client = chromadb.PersistentClient(path=db_path)
        self.embedding_fn = embedding_fn or embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )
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
