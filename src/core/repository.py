from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import DATABASE_PATH, PROCESSED_DATA_DIR, SQLITE_BUSY_TIMEOUT_MS, SQLITE_ENABLE_WAL
from src.core.utils.string_cleaner import clean_display_text


class DatabaseTool:
    REPORT_FILE_PREFIX = "report_"
    LEGACY_REPORT_FILE_PREFIXES = ("AI_Marketing_Intelligence_Report_",)
    RUNS_DIRNAME = "agent_traces"
    REQUIRED_TABLES = {
        "sales",
        "marketing_campaigns",
        "social_sentiment",
        "sales_performance",
        "competitor_products",
    }
    DESTRUCTIVE_KEYWORDS = {
        "DROP",
        "DELETE",
        "UPDATE",
        "INSERT",
        "ALTER",
        "TRUNCATE",
        "EXEC",
        "CREATE",
        "PRAGMA",
        "ATTACH",
        "DETACH",
        "VACUUM",
        "REINDEX",
        "ANALYZE",
        "REPLACE",
        "EXPLAIN",
        "SAVEPOINT",
        "RELEASE",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
    }
    BLOCKED_QUERY_PATTERNS = (
        r"\bsqlite_master\b",
        r"\bsqlite_schema\b",
        r"\bsqlite_temp_master\b",
        r"\bsqlite_temp_schema\b",
        r"\bpragma_[a-z_]+\b",
        r"\binformation_schema\b",
        r"\bpg_[a-z_]+\b",
        r"\bload_extension\b",
        r"/\*",
        r"\*/",
        r"--",
        r"\binto\s+outfile\b",
    )
    RECOMMENDED_INDEXES = (
        "CREATE INDEX IF NOT EXISTS idx_sales_campaign_id ON sales(campaign_id)",
        "CREATE INDEX IF NOT EXISTS idx_sales_model_region ON sales(model_name, region)",
        "CREATE INDEX IF NOT EXISTS idx_sales_launch_date ON sales(launch_date)",
        "CREATE INDEX IF NOT EXISTS idx_campaigns_channel_roi ON marketing_campaigns(channel, roi DESC)",
        "CREATE INDEX IF NOT EXISTS idx_campaigns_date_range ON marketing_campaigns(start_date, end_date)",
        "CREATE INDEX IF NOT EXISTS idx_sales_performance_month_model ON sales_performance(month_period, model_name)",
        "CREATE INDEX IF NOT EXISTS idx_sentiment_keyword_mentions ON social_sentiment(keyword, total_mentions DESC)",
        "CREATE INDEX IF NOT EXISTS idx_competitor_model_price ON competitor_products(model_name, current_price)",
    )

    def __init__(self, db_path: str | Path | None = None, processed_dir: str | Path | None = None) -> None:
        self.db_path = Path(db_path or DATABASE_PATH)
        self.processed_dir = Path(processed_dir or PROCESSED_DATA_DIR)
        self.runs_dir = self.processed_dir / self.RUNS_DIRNAME
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_indexes()

    _SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

    def _apply_connection_pragmas(self, conn: sqlite3.Connection, read_only: bool) -> None:
        conn.execute(f"PRAGMA busy_timeout = {SQLITE_BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA foreign_keys = ON")
        if not read_only:
            if SQLITE_ENABLE_WAL:
                conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
        if read_only:
            conn.execute("PRAGMA query_only = ON")

    def _connect(self, read_only: bool = False) -> sqlite3.Connection:
        if read_only:
            conn = sqlite3.connect(
                f"{self.db_path.resolve().as_uri()}?mode=ro",
                uri=True,
                timeout=max(SQLITE_BUSY_TIMEOUT_MS / 1000, 1),
            )
        else:
            conn = sqlite3.connect(str(self.db_path), timeout=max(SQLITE_BUSY_TIMEOUT_MS / 1000, 1))
        conn.row_factory = sqlite3.Row
        self._apply_connection_pragmas(conn, read_only=read_only)
        return conn

    def _ensure_indexes(self) -> None:
        if not self.db_path.exists():
            return
        expected_names = {
            "idx_sales_campaign_id",
            "idx_sales_model_region",
            "idx_sales_launch_date",
            "idx_campaigns_channel_roi",
            "idx_campaigns_date_range",
            "idx_sales_performance_month_model",
            "idx_sentiment_keyword_mentions",
            "idx_competitor_model_price",
        }
        try:
            with closing(self._connect(read_only=True)) as ro_conn:
                jm_row = ro_conn.execute("PRAGMA journal_mode").fetchone()
                jm = str(jm_row[0]).lower() if jm_row is not None else ""
                existing: set[str] = set()
                for table in self.REQUIRED_TABLES:
                    for row in ro_conn.execute(f"PRAGMA index_list({table})").fetchall():
                        existing.add(str(row["name"]))
            wal_ok = (not SQLITE_ENABLE_WAL) or (jm == "wal")
            if wal_ok and expected_names.issubset(existing):
                return
        except sqlite3.Error:
            pass

        with closing(self._connect()) as conn:
            for statement in self.RECOMMENDED_INDEXES:
                try:
                    conn.execute(statement)
                except sqlite3.OperationalError:
                    pass
            conn.commit()

    def _iter_report_paths(self) -> list[Path]:
        report_paths = {
            *self.processed_dir.glob(f"{self.REPORT_FILE_PREFIX}*.md"),
        }
        for prefix in self.LEGACY_REPORT_FILE_PREFIXES:
            report_paths.update(self.processed_dir.glob(f"{prefix}*.md"))
        return sorted(report_paths, key=lambda item: item.stat().st_mtime, reverse=True)

    def _iter_dashboard_files(self) -> list[Path]:
        files = self.runs_dir.glob("*_dashboard.json")
        return sorted(files, key=lambda item: item.stat().st_mtime, reverse=True)

    @staticmethod
    def _report_title_from_content(content: str) -> str:
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("# "):
                return stripped[2:].strip()
        return "AI Marketing Intelligence Report"

    def database_exists(self) -> bool:
        return self.db_path.exists()

    def validate_schema(self) -> list[str]:
        if not self.database_exists():
            return ["Database file is missing."]

        try:
            with closing(self._connect(read_only=True)) as conn:
                rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        except (OSError, sqlite3.Error):
            return ["Marketing SQLite database cannot be read."]
        existing = {row["name"] for row in rows}
        missing = sorted(self.REQUIRED_TABLES - existing)
        return [f"Missing required table: {name}" for name in missing]

    def fetch_rows(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(self._connect(read_only=True)) as conn:
            return [dict(row) for row in conn.execute(query, params).fetchall()]

    def fetch_one(self, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with closing(self._connect(read_only=True)) as conn:
            row = conn.execute(query, params).fetchone()
        return dict(row) if row else None

    def validate_dynamic_query(self, query: str) -> str:
        normalized = (query or "").strip()
        if not normalized:
            raise ValueError("Empty SQL query is not allowed.")

        if any(re.search(pattern, normalized, flags=re.IGNORECASE) for pattern in self.BLOCKED_QUERY_PATTERNS):
            raise ValueError("Dynamic SQL attempted to access a blocked system object or comment syntax.")

        stripped = re.sub(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"", "''", normalized)
        stripped_upper = stripped.upper()

        if not stripped_upper.lstrip().startswith("SELECT"):
            raise ValueError("Only SELECT statements are allowed for dynamic SQL execution.")

        if any(re.search(rf"\b{word}\b", stripped_upper) for word in self.DESTRUCTIVE_KEYWORDS):
            raise ValueError("Dynamic SQL contains a blocked keyword.")

        if any(re.search(pattern, stripped_upper, flags=re.IGNORECASE) for pattern in self.BLOCKED_QUERY_PATTERNS):
            raise ValueError("Dynamic SQL attempted to access a blocked system object or comment syntax.")

        if ";" in stripped:
            if stripped.rstrip().count(";") > 1 or not stripped.rstrip().endswith(";"):
                raise ValueError("Only one SQL statement is allowed.")

        if not re.search(r"\bLIMIT\s+\d+\b", stripped_upper):
            normalized = normalized.rstrip().rstrip(";") + " LIMIT 50"

        return normalized

    def execute_safe_query(
        self,
        query: str,
        params: tuple[Any, ...] = (),
        *,
        timeout_seconds: float = 5.0,
    ) -> list[dict[str, Any]]:
        validated = self.validate_dynamic_query(query)
        deadline = time.monotonic() + max(timeout_seconds, 0.01)

        def _progress_abort() -> int:
            return 1 if time.monotonic() > deadline else 0

        with closing(self._connect(read_only=True)) as conn:
            conn.set_progress_handler(_progress_abort, 5000)
            try:
                return [dict(row) for row in conn.execute(validated, params).fetchall()]
            except sqlite3.OperationalError as exc:
                if "interrupted" in str(exc).lower():
                    raise ValueError("SQL query exceeded execution timeout.") from exc
                raise
            finally:
                conn.set_progress_handler(None, 0)

    def list_indexes(self) -> dict[str, list[str]]:
        output: dict[str, list[str]] = {}
        with closing(self._connect(read_only=True)) as conn:
            for table in sorted(self.REQUIRED_TABLES):
                rows = conn.execute(f"PRAGMA index_list({table})").fetchall()
                output[table] = [row["name"] for row in rows]
        return output

    def storage_status(self) -> dict[str, Any]:
        journal_mode = "unknown"
        try:
            with closing(self._connect(read_only=True)) as conn:
                row = conn.execute("PRAGMA journal_mode").fetchone()
                journal_mode = str(row[0]) if row is not None else "unknown"
        except (OSError, sqlite3.Error):
            journal_mode = "unknown"

        return {
            "read_only": True,
            "wal_active": journal_mode.lower() == "wal",
            "journal_mode": journal_mode,
            "busy_timeout_ms": SQLITE_BUSY_TIMEOUT_MS,
        }

    def schema_reference(self) -> dict[str, list[str]]:
        output: dict[str, list[str]] = {}
        with closing(self._connect(read_only=True)) as conn:
            for table in sorted(self.REQUIRED_TABLES):
                rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
                output[table] = [row["name"] for row in rows]
        return output

    def load_snapshot(self) -> dict[str, Any]:
        schema_errors = self.validate_schema()
        if schema_errors:
            raise ValueError("; ".join(schema_errors))

        sales = self.fetch_rows("SELECT * FROM sales")
        campaigns = self.fetch_rows("SELECT * FROM marketing_campaigns")
        sentiments = self.fetch_rows(
            """
            SELECT keyword, positive_score, negative_score, total_mentions, top_complaint,
                   trending_platform, top_emotion
            FROM social_sentiment
            ORDER BY total_mentions DESC
            """
        )
        performance = self.fetch_rows(
            "SELECT month_period, model_name, units_sold, revenue FROM sales_performance ORDER BY month_period ASC"
        )
        competitors = self.fetch_rows(
            "SELECT brand, model_name, current_price, strengths, weaknesses FROM competitor_products"
        )
        campaign_sales = self.fetch_rows(
            """
            SELECT COALESCE(mc.campaign_name, 'Organic / Unattributed') AS campaign_name,
                   COALESCE(mc.channel, 'Unknown') AS channel,
                   SUM(s.units_sold * s.unit_price) AS revenue,
                   SUM(s.units_sold) AS units_sold
            FROM sales s
            LEFT JOIN marketing_campaigns mc ON mc.id = s.campaign_id
            GROUP BY COALESCE(mc.campaign_name, 'Organic / Unattributed'), COALESCE(mc.channel, 'Unknown')
            ORDER BY revenue DESC
            """
        )

        return {
            "sales": sales,
            "campaigns": campaigns,
            "sentiments": sentiments,
            "performance": performance,
            "competitors": competitors,
            "campaign_sales": campaign_sales,
            "snapshot_time": datetime.utcnow().isoformat(),
        }

    def _safe_run_artifact_path(self, run_id: str, suffix: str) -> Path | None:
        rid = str(run_id or "").strip()
        if not rid or ".." in rid or "/" in rid or "\\" in rid or "\x00" in rid:
            return None
        if not self._SAFE_RUN_ID_RE.fullmatch(rid):
            return None
        runs_root = self.runs_dir.resolve()
        candidate = (self.runs_dir / f"{rid}{suffix}").resolve()
        if not candidate.is_relative_to(runs_root):
            return None
        return candidate

    def load_dashboard_artifact(self, run_id: str) -> dict[str, Any] | None:
        dashboard_path = self._safe_run_artifact_path(run_id, "_dashboard.json")
        if dashboard_path is None:
            return None
        try:
            return json.loads(dashboard_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def load_agent_logs(self, run_id: str) -> list[dict[str, Any]]:
        logs_path = self._safe_run_artifact_path(run_id, "_agent_logs.json")
        if logs_path is None:
            return []
        try:
            records = json.loads(logs_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(records, list):
            return []
        return [
            {**record, "message": clean_display_text(str(record.get("message") or ""))}
            for record in records if isinstance(record, dict)
        ]

    def save_run_artifacts(
        self,
        run_id: str,
        dashboard_data: dict[str, Any],
        report_markdown: str,
        agent_logs: list[dict[str, Any]],
        response_markdown: str | None = None,
        artifact_payload: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        report_path = self.processed_dir / f"{self.REPORT_FILE_PREFIX}{run_id}_{timestamp}.md"
        dashboard_path = self.runs_dir / f"{run_id}_dashboard.json"
        logs_path = self.runs_dir / f"{run_id}_agent_logs.json"
        report_id = report_path.stem

        report_path.write_text(report_markdown, encoding="utf-8")
        logs_path.write_text(json.dumps(agent_logs, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

        dashboard_payload = deepcopy(dashboard_data)
        last_run = dict(dashboard_payload.get("last_run", {}))
        last_run.update(
            {
                "run_id": run_id,
                "report_id": report_id,
                "report_path": str(report_path),
                "dashboard_path": str(dashboard_path),
                "logs_path": str(logs_path),
            }
        )
        dashboard_payload["last_run"] = last_run
        dashboard_payload["response_markdown"] = response_markdown
        dashboard_payload["report_markdown"] = report_markdown
        dashboard_payload["artifact"] = artifact_payload
        dashboard_payload["agent_logs"] = agent_logs
        dashboard_path.write_text(json.dumps(dashboard_payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

        return {
            "report_path": str(report_path),
            "dashboard_path": str(dashboard_path),
            "logs_path": str(logs_path),
            "report_id": report_id,
        }

    def list_reports(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in self._iter_report_paths():
            stem = path.stem
            normalized_stem = stem
            for prefix in (self.REPORT_FILE_PREFIX, *self.LEGACY_REPORT_FILE_PREFIXES):
                if normalized_stem.startswith(prefix):
                    normalized_stem = normalized_stem.replace(prefix, "", 1)
                    break
            content = path.read_text(encoding="utf-8")
            run_id = normalized_stem.split("_")[0] if normalized_stem else None
            records.append(
                {
                    "id": stem,
                    "filename": path.name,
                    "title": self._report_title_from_content(content),
                    "created_at": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc),
                    "size_kb": round(path.stat().st_size / 1024.0, 2),
                    "run_id": run_id,
                }
            )
        return records

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        for record in self.list_reports():
            if record["id"] == report_id or record["filename"] == report_id:
                path = self.processed_dir / record["filename"]
                return {
                    **record,
                    "content": path.read_text(encoding="utf-8"),
                }
        return None

    def latest_report_name(self) -> str | None:
        reports = self.list_reports()
        return reports[0]["filename"] if reports else None

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        runs: list[dict[str, Any]] = []
        seen_run_ids: set[str] = set()
        for dashboard_path in self._iter_dashboard_files():
            try:
                payload = json.loads(dashboard_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            last_run = payload.get("last_run", {})
            run_id = last_run.get("run_id") or dashboard_path.stem.replace("_dashboard", "")
            if run_id in seen_run_ids:
                continue
            seen_run_ids.add(run_id)
            report_path = last_run.get("report_path")
            runs.append(
                {
                    "run_id": run_id,
                    "status": last_run.get("status", "unknown"),
                    "started_at": last_run.get("started_at"),
                    "completed_at": last_run.get("completed_at"),
                    "report_path": report_path,
                    "dashboard_path": str(dashboard_path),
                    "report_exists": bool(report_path and Path(report_path).exists()),
                }
            )
            if len(runs) >= limit:
                break
        return runs
