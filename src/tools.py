import json
import logging
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Optional

from ddgs import DDGS
from dotenv import load_dotenv
from tabulate import tabulate

from src.lightweight_tools import BaseTool, tool
from src.core.repository import DatabaseTool

load_dotenv()

logger = logging.getLogger("marketing_tools")


def retry_with_backoff(max_retries: int = 3, initial_delay: float = 1.0, backoff_factor: float = 2.0):
    """Decorator implementation of exponential backoff for API-like calls."""

    def decorator(func):
        def wrapper(*args, **kwargs):
            delay = initial_delay
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as exc:  # pragma: no cover - defensive retry logic
                    last_exception = exc
                    if attempt == max_retries:
                        break

                    err_msg = str(exc)
                    is_retryable = any(
                        key in err_msg for key in ["Timeout", "504", "502", "503", "429", "RateLimit", "Connection"]
                    )
                    if not is_retryable:
                        raise exc

                    logger.warning(
                        "Tool %s failed (Attempt %s/%s). Retrying in %ss...",
                        func.__name__,
                        attempt + 1,
                        max_retries + 1,
                        delay,
                    )
                    time.sleep(delay)
                    delay *= backoff_factor
            raise last_exception

        return wrapper

    return decorator


def sanitize_vietnamese_text(text: str, db_path: Optional[str] = None) -> str:
    """Strip CJK chars and replace generic categories with the top-selling model."""
    if not text:
        return ""

    cjk_pattern = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
    text = cjk_pattern.sub("", text)

    hallucination_terms = ["Äiá»‡n tá»­", "Electronics", "Smartphone", "Äiá»‡n thoáº¡i", "Thiáº¿t bá»‹ di Ä‘á»™ng"]
    if any(term in text for term in hallucination_terms):
        try:
            if not db_path:
                from src.config import DATABASE_PATH

                db_path = str(DATABASE_PATH)

            db_uri = f"{Path(db_path).resolve().as_uri()}?mode=ro"
            with closing(sqlite3.connect(db_uri, uri=True, timeout=5.0)) as conn:
                conn.execute("PRAGMA busy_timeout = 5000")
                conn.execute("PRAGMA query_only = ON")
                cur = conn.cursor()
                cur.execute("SELECT model_name FROM sales GROUP BY model_name ORDER BY SUM(units_sold) DESC LIMIT 1")
                top_model = cur.fetchone()
                if top_model:
                    for term in hallucination_terms:
                        text = text.replace(term, top_model[0])
        except Exception as exc:  # pragma: no cover - defensive fallback
            logger.error("Sanitizer Revert failed: %s", exc)

    return text.strip()


class EnterpriseDataTools:
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            from src.config import DATABASE_PATH

            self.db_path = str(DATABASE_PATH)
        else:
            self.db_path = db_path
        self.repository = DatabaseTool(db_path=self.db_path)

    def _validate_query(self, query: str) -> str:
        return self.repository.validate_dynamic_query(query)

    def is_vector_db_empty(
        self,
        vector_db_path: Optional[str] = None,
        content_dir: Optional[str] = None,
    ) -> bool:
        """Lightweight check whether ChromaDB brand_knowledge or source files are empty."""
        try:
            from src.vector_db import get_vector_collection_counts

            counts = get_vector_collection_counts(db_path=vector_db_path)
            brand_count = counts.get("brand_knowledge")
            if isinstance(brand_count, int) and brand_count > 0:
                return False
        except Exception as exc:
            logger.debug("Vector count check failed, checking content dir: %s", exc)

        from pathlib import Path
        from src.config import RAW_DATA_DIR

        target_dir = Path(content_dir) if content_dir else (RAW_DATA_DIR / "marketing_content")
        if not target_dir.exists():
            return True
        for ext in ("*.txt", "*.md"):
            for file_path in target_dir.glob(ext):
                try:
                    if file_path.stat().st_size > 0:
                        return False
                except OSError:
                    continue
        return True

    def query_marketing_db(self, query: str, output_format: str = "markdown") -> str:
        """Query the SQLite marketing intelligence DB with repository guardrails."""
        try:
            validated_query = self._validate_query(query)
            rows = self.repository.execute_safe_query(validated_query)
            if not rows:
                return "Không tìm thấy kết quả nào trong Database."

            if output_format == "markdown":
                return tabulate(rows, headers="keys", tablefmt="pipe")
            if output_format == "json":
                return json.dumps(rows, ensure_ascii=False)
            return str(rows)
        except Exception as exc:
            err_msg = str(exc)
            if "no such column: model" in err_msg.lower():
                return "Lỗi: Không có cột 'model'. Gợi ý: Hãy dùng 'model_name'."
            if "no such column: price" in err_msg.lower():
                return "Lỗi: Không có cột 'price'. Gợi ý: Dùng 'unit_price' trong bảng sales hoặc 'current_price' trong competitor_products."
            return f"SQL Error: {err_msg}"


@tool("search_internet")
def search_internet(query: str) -> str:
    """QuÃ©t internet Ä‘á»ƒ láº¥y tÃ­n hiá»‡u xu hÆ°á»›ng má»›i nháº¥t."""
    try:
        from src.core.search import DDGSSearchTool

        expanded_query = DDGSSearchTool.expand_query(query)
        ddgs_client = DDGS()
        results = list(ddgs_client.text(expanded_query, max_results=5))
        if not results:
            return f"KhÃ´ng tÃ¬m tháº¥y káº¿t quáº£ cho: {expanded_query}"

        formatted = []
        for result in results:
            formatted.append(f"TiÃªu Ä‘á»: {result['title']}\nURL: {result['href']}\nBody: {result['body']}\n")
        return "\n---\n".join(formatted)
    except Exception as exc:  # pragma: no cover - network dependent
        logger.error("Search failed: %s", exc)
        return f"Lá»—i tÃ¬m kiáº¿m (API Timeout): {exc}"


@tool("read_marketing_content")
def read_marketing_content(file_name: str) -> str:
    """Äá»c tÃ i liá»‡u marketing ná»™i bá»™ tá»« data/raw/marketing_content/."""
    from src.config import RAW_DATA_DIR

    content_dir = RAW_DATA_DIR / "marketing_content"
    safe_name = os.path.basename(file_name)
    file_path = content_dir / safe_name

    if not file_path.exists():
        available = [f.name for f in content_dir.glob("*.txt")]
        return f"File '{safe_name}' khÃ´ng tá»“n táº¡i. File kháº£ dá»¥ng: {available}"

    try:
        return file_path.read_text(encoding="utf-8")
    except Exception as exc:
        return f"Lá»—i Ä‘á»c ná»™i dung: {exc}"


@tool("save_report")
def save_report(content: str, filename: str) -> str:
    """LÆ°u bÃ¡o cÃ¡o chiáº¿n lÆ°á»£c dÆ°á»›i dáº¡ng Markdown."""
    from src.config import PROCESSED_DATA_DIR

    sanitized_content = sanitize_vietnamese_text(content)
    safe_name = os.path.basename(filename)
    if not safe_name.endswith(".md"):
        safe_name += ".md"

    full_path = PROCESSED_DATA_DIR / safe_name
    try:
        with open(full_path, "w", encoding="utf-8") as handle:
            handle.write(sanitized_content)
        return f"BÃ¡o cÃ¡o Ä‘Ã£ Ä‘Æ°á»£c lÆ°u an toÃ n táº¡i: {full_path.name}"
    except Exception as exc:
        return f"Lá»—i lÆ°u file: {exc}"


@tool("search_internal_knowledge")
def search_internal_knowledge(query: str) -> str:
    """TÃ¬m kiáº¿m ngá»¯ nghÄ©a trong Brand Knowledge Base."""
    try:
        from src.vector_db import BrandKnowledgeDB

        kb = BrandKnowledgeDB()
        if kb.ensure_brand_knowledge_fresh():
            logger.info("Brand Knowledge Base Ä‘Ã£ Ä‘Æ°á»£c Ä‘á»“ng bá»™ láº¡i tá»« marketing content.")
        return kb.search(query, n_results=3, score_threshold=0.45)
    except Exception as exc:  # pragma: no cover - vector runtime dependent
        logger.error("search_internal_knowledge failed: %s", exc)
        return f"Lá»—i Vector DB: {exc}. HÃ£y dÃ¹ng tool 'read_marketing_content' Ä‘á»ƒ Ä‘á»c file trá»±c tiáº¿p."


@tool("create_sales_chart")
def create_sales_chart(data_json: str, title: str, chart_type: str = "bar") -> str:
    """Legacy chart export helper. Frontend is the primary chart renderer."""
    from src.config import PROCESSED_DATA_DIR

    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return "Lá»—i: mÃ´i trÆ°á»ng runtime hiá»‡n khÃ´ng cÃ i matplotlib vÃ¬ biá»ƒu Ä‘á»“ Ä‘Ã£ Ä‘Æ°á»£c Æ°u tiÃªn render á»Ÿ frontend."

    try:
        data = json.loads(data_json)
    except json.JSONDecodeError as exc:
        return f"Lá»—i JSON khÃ´ng há»£p lá»‡: {exc}. Gá»£i Ã½: '[{{\"label\": \"A\", \"value\": 100}}, ...]'"

    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        return "Lá»—i: JSON pháº£i lÃ  máº£ng cÃ¡c object, VD: '[{\"label\": \"A\", \"value\": 100}]'"

    try:
        if not data or len(data[0].keys()) < 2:
            return "Lá»—i: Dá»¯ liá»‡u JSON cáº§n Ã­t nháº¥t 2 cá»™t (label, value)."

        columns = list(data[0].keys())
        labels = [str(row.get(columns[0], "")) for row in data]
        values = [row.get(columns[1]) for row in data]
        if not all(isinstance(value, (int, float)) for value in values):
            sample_type = type(next((value for value in values if value is not None), "")).__name__
            return f"Lá»—i: Cá»™t '{columns[1]}' pháº£i lÃ  sá»‘. Nháº­n Ä‘Æ°á»£c: {sample_type}"

        plt.figure(figsize=(10, 6))
        plt.bar(labels, values, color="skyblue")
        plt.title(title)
        plt.xticks(rotation=45)
        plt.tight_layout()

        filename = f"chart_{int(time.time())}.png"
        save_path = PROCESSED_DATA_DIR / filename
        plt.savefig(save_path)
        plt.close()
        return f"Biá»ƒu Ä‘á»“ Ä‘Ã£ Ä‘Æ°á»£c táº¡o: {filename}"
    except Exception as exc:
        return f"Lá»—i táº¡o biá»ƒu Ä‘á»“: {exc}"


class SignalUpdateTool(BaseTool):
    name: str = "signal_update"
    description: str = (
        "Ghi nháº­n bÃ i há»c chiáº¿n lÆ°á»£c (learning signals) vÃ o memory.db "
        "Ä‘á»ƒ Agent chu ká»³ sau khÃ´ng láº·p láº¡i cÃ¹ng má»™t lá»—i."
    )

    def _run(self, insight_type: str, learning_content: str) -> str:
        from src.memory import write_signal

        sanitized = sanitize_vietnamese_text(learning_content)
        return write_signal(insight_type=insight_type, learning_content=sanitized)

