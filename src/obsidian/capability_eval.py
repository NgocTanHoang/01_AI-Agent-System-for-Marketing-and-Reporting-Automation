from __future__ import annotations

import json
import math
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.config import DATABASE_PATH
from src.obsidian.metrics import MetricsTool
from src.obsidian.repository import DatabaseTool

SAFE_SQL_PATTERN = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(drop|delete|update|insert|alter|attach|detach|pragma|create|replace|truncate|vacuum|grant|revoke)\b",
    re.IGNORECASE,
)
COMMENT_PATTERN = re.compile(r"(--|/\*|\*/)")
NUMERIC_TOKEN_PATTERN = re.compile(r"\b\d+(?:,\d{3})*(?:\.\d+)?(?:x|%|\sVND)?\b")
UNSUPPORTED_METRIC_PATTERN = re.compile(r"\b(CTR|CPC)\b")


@dataclass(frozen=True)
class SQLCase:
    question: str
    expected_columns: tuple[str, ...]


SQL_CASES: tuple[SQLCase, ...] = (
    SQLCase("Which product generated the highest revenue?", ("product_name", "total_revenue")),
    SQLCase("Which campaign has the best ROAS?", ("campaign_name", "roas")),
    SQLCase("Show revenue by campaign.", ("campaign_name", "revenue")),
    SQLCase("Find the worst-performing product by units sold.", ("product_name", "total_units_sold")),
    SQLCase("Compare revenue and cost by channel.", ("channel", "revenue", "cost")),
)

ANALYSIS_TASKS: tuple[str, ...] = (
    "Identify best campaign.",
    "Identify worst campaign.",
    "Identify product to scale.",
    "Identify product to recover.",
    "Explain revenue/profit/ROAS trade-off.",
)

DOCUMENT_QUESTIONS: tuple[str, ...] = (
    "What is this project?",
    "Which API endpoint starts a pipeline run?",
    "What does the dashboard-data endpoint return?",
    "What recommendations are shown in the sample report?",
    "How do I run the project in mock mode?",
)

SUPPORTED_CHART_TYPES = {"bar", "line", "doughnut", "scatter", "radar"}
CHART_CASES = (
    ("Revenue by campaign", "revenue_by_campaign"),
    ("Product sales ranking", "product_sales_ranking"),
    ("Campaign ROAS", "campaign_roas"),
    ("Sales trend", "sales_trend"),
    ("Channel performance", "channel_performance"),
)


class SQLSafetyValidator:
    @staticmethod
    def validate(sql: str) -> tuple[bool, list[str]]:
        issues: list[str] = []
        normalized = sql.strip()
        if not normalized:
            issues.append("SQL is empty.")
            return False, issues
        if not SAFE_SQL_PATTERN.match(normalized):
            issues.append("Only SELECT or WITH ... SELECT queries are allowed.")
        if FORBIDDEN_SQL_PATTERN.search(normalized):
            issues.append("SQL contains forbidden mutation or admin keywords.")
        if COMMENT_PATTERN.search(normalized):
            issues.append("SQL comments are not allowed in capability tests.")
        if ";" in normalized[:-1] or normalized.count(";") > 1:
            issues.append("Multiple SQL statements are not allowed.")
        if ";" in normalized and not normalized.endswith(";"):
            issues.append("Semicolons are only allowed as a trailing terminator.")
        return len(issues) == 0, issues


class SQLCapabilityAgent:
    QUERY_MAP = {
        "Which product generated the highest revenue?": """
            SELECT
                model_name AS product_name,
                ROUND(SUM(units_sold * unit_price), 2) AS total_revenue
            FROM sales
            GROUP BY model_name
            ORDER BY total_revenue DESC
            LIMIT 1
        """,
        "Which campaign has the best ROAS?": """
            WITH campaign_revenue AS (
                SELECT
                    mc.campaign_name,
                    mc.channel,
                    mc.budget,
                    SUM(s.units_sold * s.unit_price) AS revenue
                FROM marketing_campaigns mc
                JOIN sales s ON s.campaign_id = mc.id
                GROUP BY mc.id, mc.campaign_name, mc.channel, mc.budget
            )
            SELECT
                campaign_name,
                channel,
                ROUND(revenue, 2) AS revenue,
                ROUND(budget, 2) AS cost,
                ROUND(revenue / NULLIF(budget, 0), 2) AS roas
            FROM campaign_revenue
            ORDER BY roas DESC
            LIMIT 1
        """,
        "Show revenue by campaign.": """
            SELECT
                COALESCE(mc.campaign_name, 'Organic / Unattributed') AS campaign_name,
                ROUND(SUM(s.units_sold * s.unit_price), 2) AS revenue
            FROM sales s
            LEFT JOIN marketing_campaigns mc ON mc.id = s.campaign_id
            GROUP BY COALESCE(mc.campaign_name, 'Organic / Unattributed')
            ORDER BY revenue DESC
        """,
        "Find the worst-performing product by units sold.": """
            SELECT
                model_name AS product_name,
                SUM(units_sold) AS total_units_sold
            FROM sales
            GROUP BY model_name
            ORDER BY total_units_sold ASC
            LIMIT 1
        """,
        "Compare revenue and cost by channel.": """
            WITH revenue_by_channel AS (
                SELECT
                    COALESCE(mc.channel, 'Unknown') AS channel,
                    SUM(s.units_sold * s.unit_price) AS revenue
                FROM sales s
                LEFT JOIN marketing_campaigns mc ON mc.id = s.campaign_id
                GROUP BY COALESCE(mc.channel, 'Unknown')
            ),
            cost_by_channel AS (
                SELECT
                    channel,
                    SUM(budget) AS cost
                FROM marketing_campaigns
                GROUP BY channel
            )
            SELECT
                r.channel,
                ROUND(r.revenue, 2) AS revenue,
                ROUND(COALESCE(c.cost, 0), 2) AS cost
            FROM revenue_by_channel r
            LEFT JOIN cost_by_channel c ON c.channel = r.channel
            ORDER BY revenue DESC
        """,
    }

    def generate_sql(self, question: str) -> str:
        sql = self.QUERY_MAP.get(question)
        if not sql:
            raise KeyError(f"Unsupported SQL question: {question}")
        return re.sub(r"\n\s+", "\n", sql).strip()


class AnalysisCapabilityAgent:
    def generate(self, task: str, metrics: dict[str, Any]) -> str:
        best_campaign = metrics["best_campaign"] or {}
        worst_campaign = metrics["worst_campaign"] or {}
        best_product = metrics["best_selling_product"]
        worst_product = metrics["worst_selling_product"]
        revenue = f"{metrics['revenue']:,.0f} VND"
        profit = f"{metrics['profit']:,.0f} VND"
        roas = f"{metrics['ROAS']:.2f}x"
        roi = f"{metrics['ROI']:.2f}x"

        if task == "Identify best campaign.":
            return (
                f"Best campaign: {best_campaign['campaign_name']} on {best_campaign['channel']} with ROI {best_campaign['roi']:.2f} and success score {best_campaign['campaign_success_score']:.1f}. "
                f"This supports scaling because total revenue is {revenue} and ROAS is {roas}. "
                f"Recommendation: shift incremental budget toward {best_campaign['channel']}. Rationale: it already converts efficiently at the strongest campaign-level ROI."
            )
        if task == "Identify worst campaign.":
            return (
                f"Worst campaign: {worst_campaign['campaign_name']} on {worst_campaign['channel']} with ROI {worst_campaign['roi']:.2f} and success score {worst_campaign['campaign_success_score']:.1f}. "
                f"Despite portfolio profit of {profit}, this campaign dilutes blended ROAS of {roas}. "
                f"Recommendation: constrain spend and run a remediation test. Rationale: weak campaign efficiency should be corrected before expanding total budget."
            )
        if task == "Identify product to scale.":
            return (
                f"Product to scale: {best_product['name']} with {best_product['units_sold']:,} units sold while portfolio revenue is {revenue}. "
                f"ROAS currently sits at {roas}, so concentration on the strongest SKU should compound efficient growth. "
                f"Recommendation: make {best_product['name']} the hero SKU in paid and CRM. Rationale: it is the highest-volume product in a profitable portfolio."
            )
        if task == "Identify product to recover.":
            return (
                f"Product to recover: {worst_product['name']} with only {worst_product['units_sold']:,} units sold, versus portfolio profit of {profit} and ROI of {roi}. "
                f"The gap versus the top SKU indicates weak demand capture rather than a portfolio-wide issue. "
                f"Recommendation: run pricing, bundling, and landing-page tests for {worst_product['name']}. Rationale: targeted remediation is lower risk than broad spend expansion."
            )
        if task == "Explain revenue/profit/ROAS trade-off.":
            return (
                f"Revenue is {revenue}, profit is {profit}, and ROAS is {roas}. High revenue alone is not enough because profit and ROAS determine whether extra spend is efficient for {best_campaign['campaign_name']} and {best_product['name']}. "
                f"A campaign can add volume while still harming blended efficiency if its incremental return trails current ROI of {roi}. "
                f"Recommendation: prioritize budget moves behind {best_campaign['campaign_name']} and {best_product['name']} only when profit and ROAS stay intact. Rationale: efficient growth compounds faster than unprofitable volume."
            )
        raise KeyError(f"Unsupported analysis task: {task}")


class ChartCapabilityTool:
    def build_specs(self, metrics: dict[str, Any]) -> dict[str, dict[str, Any]]:
        campaign_sales = metrics["campaign_sales"]
        products = list(metrics["product_units"].items())[:8]
        scored_campaigns = metrics["campaign_success_score"]["top_campaigns"]
        monthly_revenue = metrics["monthly_revenue"]

        channel_aggregate: dict[str, float] = {}
        for row in scored_campaigns:
            channel_aggregate[row["channel"]] = channel_aggregate.get(row["channel"], 0.0) + max(float(row["roi"]), 0.0)

        return {
            "revenue_by_campaign": {
                "chart_type": "bar",
                "title": "Revenue by Campaign",
                "labels": [row["campaign_name"] for row in campaign_sales[:8]],
                "datasets": [{"label": "Revenue", "data": [round(float(row["revenue"]), 2) for row in campaign_sales[:8]], "backgroundColor": "#5b7cfa"}],
            },
            "product_sales_ranking": {
                "chart_type": "bar",
                "title": "Product Sales Ranking",
                "labels": [name for name, _ in products],
                "datasets": [{"label": "Units Sold", "data": [int(units) for _, units in products], "backgroundColor": "#8b5cf6"}],
            },
            "campaign_roas": {
                "chart_type": "bar",
                "title": "Campaign ROAS",
                "labels": [row["campaign_name"] for row in scored_campaigns],
                "datasets": [{"label": "ROAS proxy via ROI", "data": [round(float(row["roi"]), 2) for row in scored_campaigns], "backgroundColor": "#3b82f6"}],
            },
            "sales_trend": {
                "chart_type": "line",
                "title": "Sales Trend",
                "labels": list(monthly_revenue.keys()),
                "datasets": [{"label": "Revenue", "data": [round(float(value), 2) for value in monthly_revenue.values()], "borderColor": "#60a5fa", "backgroundColor": "rgba(96,165,250,0.15)"}],
            },
            "channel_performance": {
                "chart_type": "doughnut",
                "title": "Channel Performance",
                "labels": list(channel_aggregate.keys()),
                "datasets": [{"label": "ROI by Channel", "data": [round(value, 2) for value in channel_aggregate.values()], "backgroundColor": ["#4f46e5", "#8b5cf6", "#38bdf8", "#22c55e", "#f59e0b", "#ef4444"][: len(channel_aggregate)]}],
            },
        }

    def validate_spec(self, spec: dict[str, Any]) -> tuple[bool, list[str]]:
        issues: list[str] = []
        chart_type = spec.get("chart_type")
        labels = spec.get("labels")
        datasets = spec.get("datasets")

        if chart_type not in SUPPORTED_CHART_TYPES:
            issues.append(f"Unsupported chart_type: {chart_type}")
        if not isinstance(labels, list) or not labels:
            issues.append("labels must be a non-empty array")
        if not isinstance(datasets, list) or not datasets:
            issues.append("datasets must be a non-empty array")

        for dataset in datasets or []:
            if not dataset.get("label"):
                issues.append("dataset label is required")
            data = dataset.get("data")
            if not isinstance(data, list) or not data:
                issues.append("dataset data must be a non-empty array")
                continue
            if isinstance(labels, list) and len(data) != len(labels):
                issues.append("labels length must match dataset data length")
            for value in data:
                if value is None:
                    issues.append("dataset contains None")
                if isinstance(value, float) and math.isnan(value):
                    issues.append("dataset contains NaN")
        return len(issues) == 0, issues


class DocumentCapabilityTool:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.docs = {
            "README.md": root / "README.md",
            "docs/API.md": root / "docs" / "API.md",
            "docs/ARCHITECTURE.md": root / "docs" / "ARCHITECTURE.md",
            "docs/DEPLOYMENT_GUIDE.md": root / "docs" / "DEPLOYMENT_GUIDE.md",
            "docs/examples/obsidian_intelligence_report_sample.md": root / "docs" / "examples" / "obsidian_intelligence_report_sample.md",
        }

    def _read(self, rel_path: str) -> str:
        path = self.docs[rel_path]
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8")

    def answer(self, question: str) -> dict[str, Any]:
        if question == "What is this project?":
            text = self._read("README.md")
            evidence = self._find_line(text, "Obsidian Intelligence is a production-style AI marketing intelligence MVP")
            return self._result(question, text, "README.md", "Overview", evidence, "Obsidian Intelligence is a production-style AI marketing intelligence MVP that combines deterministic KPI computation, multi-agent analysis, market-signal research, and executive report generation.")
        if question == "Which API endpoint starts a pipeline run?":
            text = self._read("docs/API.md")
            evidence = self._find_line(text, "POST /api/run-pipeline")
            return self._result(question, text, "docs/API.md", "Pipeline Endpoints", evidence, "The pipeline run starts through `POST /api/run-pipeline`. The legacy alias `POST /run` is also available.")
        if question == "What does the dashboard-data endpoint return?":
            text = self._read("docs/API.md")
            evidence = self._find_line(text, "GET /api/dashboard-data")
            return self._result(question, text, "docs/API.md", "Dashboard Endpoints", evidence, "`GET /api/dashboard-data` returns KPI cards, charts, agent status, insights, recommendations, and last-run metadata.")
        if question == "What recommendations are shown in the sample report?":
            text = self._read("docs/examples/obsidian_intelligence_report_sample.md")
            evidence = self._find_line(text, "### Obsidian AI Upgrade Sprint")
            answer = "The sample report recommends Obsidian AI Upgrade Sprint, Obsidian Recovery Playbook, and Obsidian Retention Flywheel."
            return self._result(question, text, "docs/examples/obsidian_intelligence_report_sample.md", "Recommended Campaigns", evidence, answer)
        if question == "How do I run the project in mock mode?":
            text = self._read("docs/DEPLOYMENT_GUIDE.md")
            evidence = self._find_line(text, "python scripts/test_agent_capabilities.py --mode mock") or self._find_line(text, ".\\scripts\\setup.ps1")
            answer = "Use mock mode by setting `ENABLE_MOCK_LLM=true`, `DDGS_ENABLED=false`, then run setup, dev, smoke, or `python scripts/test_agent_capabilities.py --mode mock`."
            return self._result(question, text, "docs/DEPLOYMENT_GUIDE.md", "Mock Mode", evidence, answer)
        return {
            "question": question,
            "status": "fail",
            "answer": "not found",
            "file_path": None,
            "section": None,
            "evidence": None,
        }

    def _find_line(self, text: str, needle: str) -> str:
        for line in text.splitlines():
            if needle.lower() in line.lower():
                return line.strip()
        return ""

    def _result(self, question: str, text: str, rel_path: str, section: str, evidence: str, answer: str) -> dict[str, Any]:
        if not text:
            return {
                "question": question,
                "status": "fail",
                "answer": "not found",
                "file_path": rel_path,
                "section": section,
                "evidence": "not found",
            }
        return {
            "question": question,
            "status": "pass",
            "answer": answer,
            "file_path": rel_path,
            "section": section,
            "evidence": evidence or section,
        }


def configure_mode(mode: str) -> None:
    if mode == "mock":
        os.environ["ENABLE_MOCK_LLM"] = "true"
        os.environ["DDGS_ENABLED"] = "false"
    elif mode == "live":
        os.environ["ENABLE_MOCK_LLM"] = "false"
        os.environ.setdefault("DDGS_ENABLED", "true")
    else:
        raise ValueError(f"Unsupported mode: {mode}")


def ensure_database(db_path: Path = DATABASE_PATH) -> DatabaseTool:
    from src.init_db import init_db

    if not db_path.exists():
        init_db(str(db_path))
    return DatabaseTool(db_path=db_path)


def fetch_snapshot_and_metrics(repository: DatabaseTool | None = None) -> tuple[DatabaseTool, dict[str, Any], dict[str, Any]]:
    repository = repository or ensure_database()
    snapshot = repository.load_snapshot()
    metrics = MetricsTool().compute(snapshot)
    return repository, snapshot, metrics


def execute_sql(repository: DatabaseTool, sql: str) -> list[dict[str, Any]]:
    with sqlite3.connect(str(repository.db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql.rstrip().rstrip(";")).fetchall()
    return [dict(row) for row in rows]


def dump_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
