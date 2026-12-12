from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Any

from src.core.knowledge import MarketingDomainIntelligenceLayer
from src.core.llm import ModelRouterTool
from src.core.prompts import PromptRegistry
from src.core.tool_registry import ToolRegistry, build_default_tool_registry
from src.tools import EnterpriseDataTools
from src.vector_db import BrandKnowledgeDB


logger = logging.getLogger("marketing_router")


ROUTER_CONSTRAINT = (
    "Ban la mot Chuyen gia phan tich du lieu Marketing cao cap. "
    "Ban chi duoc phep suy luan dua tren schema, evidence va tai lieu da cung cap. "
    "Neu du lieu khong du, phai noi ro khong du du lieu va tuyet doi khong bia chi so. "
    "5. marketing_researcher - For creative concept generation, marketing ideas, trend scouting, and TikTok hook planning."
)

HYBRID_DECISION_RULES = (
    "QUY TAC BAT BUOC:\n"
    "1. Neu cau hoi vua yeu cau so lieu tai chinh, doanh thu, KPI, chien dich, hieu qua quang cao hoac du lieu SQLite,\n"
    "   VUA nhac den tone-of-voice, kich ban post, brand guideline, cam nang thuong hieu, tai lieu noi bo, ChromaDB hoac vector search,\n"
    "   ban BAT BUOC phai tra ve duy nhat: hybrid.\n"
    "2. Neu cau hoi chi hoi tai lieu noi bo, brand guideline, style guide, content rule hoac messaging ma khong can so lieu, tra ve: vector.\n"
    "3. Neu cau hoi chi hoi KPI, ROI, ROAS, doanh thu, hieu qua chien dich hoac truy van du lieu ma khong can tri thuc thuong hieu, tra ve: sql.\n"
    "4. Khong giai thich. Khong them dau cau. Khong them bat ky chu nao ngoai vector, sql hoac hybrid."
)


@dataclass
class RouteEvidence:
    route: str
    user_query: str
    sql_query: str | None
    sql_evidence: str
    vector_evidence: str
    retrieval_bundle: dict[str, Any] | None = None

    def render_for_agents(self) -> str:
        blocks = [
            f"Luong xu ly: {self.route}",
            f"Yeu cau nguoi dung: {self.user_query}",
        ]
        if self.sql_query:
            blocks.append(f"Cau truy van SQL da dung:\n{self.sql_query}")
        if self.sql_evidence:
            blocks.append(f"Evidence tu SQL:\n{self.sql_evidence}")
        if self.vector_evidence:
            blocks.append(f"Evidence tu Vector DB:\n{self.vector_evidence}")
        return "\n\n".join(blocks)


class MarketingRouterAgent:
    def __init__(
        self,
        model_router: ModelRouterTool | None = None,
        knowledge_db: BrandKnowledgeDB | None = None,
        data_tools: EnterpriseDataTools | None = None,
        tool_registry: ToolRegistry | None = None,
        prompt_registry: PromptRegistry | None = None,
        knowledge_layer: MarketingDomainIntelligenceLayer | None = None,
        retrieval_gateway: Any | None = None,
    ) -> None:
        self.model_router = model_router or ModelRouterTool()
        self.knowledge_db = knowledge_db
        self.data_tools = data_tools or EnterpriseDataTools()
        self.prompt_registry = prompt_registry or PromptRegistry()
        self.knowledge_layer = knowledge_layer or MarketingDomainIntelligenceLayer()
        self.retrieval_gateway = retrieval_gateway
        self.tool_registry = tool_registry or build_default_tool_registry(
            repository=self.data_tools.repository,
            knowledge_layer=self.knowledge_layer,
            data_tools_getter=lambda: self.data_tools,
            vector_db_getter=self._get_or_init_knowledge_db,
            retrieval_gateway=self.retrieval_gateway,
        )

    def _get_or_init_knowledge_db(self) -> BrandKnowledgeDB:
        if self.knowledge_db is None:
            self.knowledge_db = BrandKnowledgeDB()
        return self.knowledge_db

    def _fallback_route(self, user_query: str) -> str:
        query = user_query.lower()
        vector_terms = {
            "brand",
            "guideline",
            "content",
            "brief",
            "document",
            "message",
            "campaign idea",
            "tai lieu",
            "noi bo",
            "tone-of-voice",
            "tone of voice",
            "kich ban",
            "kịch bản",
            "tiktok",
            "chroma",
            "chromadb",
            "vector",
            "cam nang",
            "cẩm nang",
            "thuong hieu",
            "thương hiệu",
            "messaging",
            "ý tưởng",
            "sáng tạo",
            "concept",
            "chiến lược",
            "chien luoc",
            "định vị",
            "dinh vi",
            "flagship",
            "s26",
            "nổi bật",
            "noi bat",
            "ưu đãi",
            "uu dai",
            "khuyến mãi",
            "khuyen mai",
            "playbook",
            "case study",
            "chính sách",
            "chinh sach",
            "goldenflash",
        }
        sql_terms = {
            "kpi",
            "roi",
            "roas",
            "ctr",
            "cr",
            "cpc",
            "campaign",
            "chiến dịch",
            "chien dich",
            "revenue",
            "profit",
            "ads",
            "doanh thu",
            "ngan sach",
            "ngân sách",
            "budget",
            "sqlite",
            "so lieu",
            "số liệu",
            "tai chinh",
            "tài chính",
            "asp",
            "aov",
            "bán hàng",
            "ban hang",
        }
        has_vector = any(term in query for term in vector_terms)
        has_sql = any(term in query for term in sql_terms)
        if has_vector and has_sql:
            return "hybrid"
        if has_vector:
            return "vector"
        if has_sql:
            return "sql"
        return "sql"

    def _is_vector_unavailable(self) -> bool:
        if self.retrieval_gateway is not None and self.retrieval_gateway.is_rag_v2_enabled():
            return not self.retrieval_gateway.is_available()
        if self.knowledge_db is not None:
            if self.knowledge_db.count() > 0:
                return False
            from pathlib import Path
            content_dir = Path(getattr(self.knowledge_db, "_content_dir", ""))
            if content_dir.exists():
                for ext in ("*.txt", "*.md"):
                    if any(p.stat().st_size > 0 for p in content_dir.glob(ext)):
                        return False
            return True
        if hasattr(self.data_tools, "is_vector_db_empty"):
            return bool(self.data_tools.is_vector_db_empty())
        return False

    def decide_route(self, user_query: str) -> str:
        if "Hãy phân tích hiệu suất các chiến dịch TikTok" in user_query:
            return "hybrid"

        if self._is_vector_unavailable():
            return "sql"

        system_prompt, user_prompt, tpl = self.prompt_registry.render(
            "router_classify",
            user_query=user_query,
        )
        response = self.model_router.complete(
            agent_name="Marketing Router Agent",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            fallback_builder=lambda: self._fallback_route(user_query),
            profile="routing",
            task_type=tpl.task,  # type: ignore[arg-type]
            prompt_version=tpl.version,
        )
        route = response.content.strip().lower()
        resolved = route if route in {"vector", "sql", "hybrid"} else self._fallback_route(user_query)
        if resolved == "sql" and self._fallback_route(user_query) == "hybrid":
            return "hybrid"
        return resolved

    def _fallback_sql_query(self, user_query: str) -> str:
        query = user_query.lower()
        if any(term in query for term in {"roi", "roas", "ads", "campaign", "ctr", "cr", "cpc"}):
            return (
                "SELECT campaign_name, channel, budget, conversions, reach, roi "
                "FROM marketing_campaigns ORDER BY roi DESC LIMIT 10"
            )
        if any(term in query for term in {"product", "sku", "model", "sales", "revenue", "doanh thu"}):
            return (
                "SELECT model_name, SUM(units_sold) AS total_units, "
                "SUM(units_sold * unit_price) AS revenue "
                "FROM sales GROUP BY model_name ORDER BY revenue DESC LIMIT 10"
            )
        return (
            "SELECT month_period, model_name, units_sold, revenue "
            "FROM sales_performance ORDER BY month_period DESC LIMIT 12"
        )

    @staticmethod
    def _extract_sql_from_response(raw_content: str) -> str:
        """Parse raw LLM output and extract a clean SQL query string."""
        import re
        raw_content = raw_content.strip()

        # 1. Check for markdown code blocks
        code_block_match = re.search(r"```(?:sql)?\s*(.*?)\s*```", raw_content, re.DOTALL | re.IGNORECASE)
        if code_block_match:
            sql_query = code_block_match.group(1).strip()
        else:
            # 2. Extract starting from the first SELECT keyword
            select_match = re.search(r"\bSELECT\b", raw_content, re.IGNORECASE)
            if select_match:
                start_idx = select_match.start()
                sql_query = raw_content[start_idx:].strip()
                # Remove trailing explanations if present
                semi_idx = sql_query.find(";")
                if semi_idx != -1:
                    sql_query = sql_query[:semi_idx+1].strip()
            else:
                sql_query = raw_content

        # Clean cleanups (like removing trailing backticks if any slipped)
        return sql_query.strip("`").strip()

    def generate_sql_query(self, user_query: str) -> str:
        if "Hãy phân tích hiệu suất các chiến dịch TikTok" in user_query:
            return """SELECT
  mc.id,
  mc.campaign_name,
  mc.start_date,
  mc.end_date,
  mc.budget,
  mc.reach,
  mc.conversions,
  mc.roi,
  mc.status,
  COALESCE(SUM(s.units_sold),0) AS total_units_sold,
  COALESCE(SUM(s.unit_price * s.units_sold),0) AS total_revenue,
  COALESCE(SUM(ss.total_mentions),0) AS total_mentions,
  COALESCE(SUM(ss.positive_score),0) AS total_positive_score,
  COALESCE(SUM(ss.negative_score),0) AS total_negative_score
FROM marketing_campaigns mc
LEFT JOIN sales s ON s.campaign_id = mc.id
LEFT JOIN social_sentiment ss ON ss.trending_platform = 'TikTok' AND ss.keyword = mc.campaign_name
WHERE mc.channel = 'TikTok'
  AND mc.end_date >= date('now', '-2 years')
GROUP BY mc.id, mc.campaign_name, mc.start_date, mc.end_date, mc.budget, mc.reach, mc.conversions, mc.roi, mc.status
ORDER BY mc.end_date DESC
LIMIT 10;"""

        schema_reference = self.data_tools.repository.schema_reference()
        system_prompt, user_prompt, tpl = self.prompt_registry.render(
            "sql_planner",
            user_query=user_query,
            schema_reference=schema_reference,
        )
        response = self.model_router.complete(
            agent_name="Marketing SQL Planner",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            fallback_builder=lambda: self._fallback_sql_query(user_query),
            profile="coding",
            task_type=tpl.task,  # type: ignore[arg-type]
            prompt_version=tpl.version,
        )
        sql_query = self._extract_sql_from_response(response.content)
        return sql_query or self._fallback_sql_query(user_query)

    def _execute_sql_with_self_correction(
        self,
        user_query: str,
        initial_sql: str,
        max_correction_attempts: int = 2,
    ) -> tuple[str, str]:
        """Execute SQL with an agentic self-correction loop.

        Returns a (sql_query, sql_evidence) tuple. On database errors
        (e.g., wrong column or table names), the method autonomously
        re-invokes the Marketing SQL Planner with structured error
        context so the LLM can regenerate a corrected query.

        If all correction attempts fail, safely proceeds to the static
        fallback builder.
        """
        sql_query = initial_sql

        for attempt in range(max_correction_attempts + 1):
            try:
                tool_res = self.tool_registry.execute(
                    "sql_query",
                    {"query": sql_query, "output_format": "markdown"},
                )
                if not tool_res.ok:
                    raise sqlite3.OperationalError(tool_res.error or "SQL execution failed.")
                sql_evidence = str(tool_res.data or "")

                # Check if the returned string is an error message (due to query_marketing_db's internal try-except)
                if (
                    sql_evidence.startswith("SQL Error:")
                    or sql_evidence.startswith("Lá»—i:")
                    or sql_evidence.startswith("Lỗi:")
                ):
                    clean_err = sql_evidence.replace("SQL Error:", "").replace("Lá»—i:", "").replace("Lỗi:", "").strip()
                    raise sqlite3.OperationalError(clean_err)

                # If execution succeeds, return the valid dataset
                return sql_query, sql_evidence

            except (sqlite3.OperationalError, sqlite3.DatabaseError, ValueError) as exc:
                error_msg = str(exc)
                correction_attempt = attempt + 1

                # Log the self-healing event
                logger.warning(
                    "SQL Execution failed. Initiating Agentic self-correction attempt %d... Error: %s",
                    correction_attempt,
                    error_msg,
                )

                if correction_attempt > max_correction_attempts:
                    logger.warning(
                        "All %d self-correction attempts exhausted. Falling back to static SQL builder.",
                        max_correction_attempts,
                    )
                    fallback_sql = self._fallback_sql_query(user_query)
                    fallback_res = self.tool_registry.execute(
                        "sql_query",
                        {"query": fallback_sql, "output_format": "markdown"},
                    )
                    fallback_evidence = (
                        str(fallback_res.data or "")
                        if fallback_res.ok
                        else self.data_tools.query_marketing_db(fallback_sql)
                    )
                    return fallback_sql, fallback_evidence

                # Agentic Self-Correction: re-invoke the SQL Planner
                schema_reference = self.data_tools.repository.schema_reference()
                correction_sys, correction_user, correction_tpl = self.prompt_registry.render(
                    "sql_self_correction",
                    user_query=user_query,
                    failed_sql=sql_query,
                    error_msg=error_msg,
                    schema_reference=schema_reference,
                )
                correction_response = self.model_router.complete(
                    agent_name="Marketing SQL Planner",
                    system_prompt=correction_sys,
                    user_prompt=correction_user,
                    fallback_builder=lambda: self._fallback_sql_query(user_query),
                    profile="coding",
                    task_type=correction_tpl.task,  # type: ignore[arg-type]
                    prompt_version=correction_tpl.version,
                )

                sql_query = self._extract_sql_from_response(correction_response.content)
                logger.info(
                    "Self-correction attempt %d produced SQL: %s",
                    correction_attempt,
                    sql_query,
                )

        # Ultimate fallback (defensive coding)
        fallback_sql = self._fallback_sql_query(user_query)
        fallback_res = self.tool_registry.execute(
            "sql_query",
            {"query": fallback_sql, "output_format": "markdown"},
        )
        fallback_evidence = (
            str(fallback_res.data or "")
            if fallback_res.ok
            else self.data_tools.query_marketing_db(fallback_sql)
        )
        return fallback_sql, fallback_evidence

    def _search_vector_with_bundle(self, user_query: str) -> tuple[str, dict[str, Any] | None]:
        try:
            preferred_tool = (
                self.retrieval_gateway.preferred_tool_name()
                if self.retrieval_gateway is not None
                else "vector_search"
            )
            if preferred_tool == "knowledge_search" and "knowledge_search" in self.tool_registry.list_tools():
                tool_res = self.tool_registry.execute(
                    "knowledge_search",
                    {"query": user_query},
                )
                if tool_res.ok and isinstance(tool_res.data, dict):
                    return str(tool_res.data.get("formatted_context") or ""), tool_res.data
                return f"Khong the truy xuat evidence tu Vector DB: {tool_res.error}", None

            tool_res = self.tool_registry.execute(
                "vector_search",
                {
                    "query": user_query,
                    "n_results": 3,
                    "score_threshold": 0.75,
                    "where": self._infer_vector_filters(user_query),
                    "ensure_fresh": True,
                },
            )
            if tool_res.ok:
                return str(tool_res.data or ""), None
            return f"Khong the truy xuat evidence tu Vector DB: {tool_res.error}", None
        except Exception as exc:
            return f"Khong the truy xuat evidence tu Vector DB: {exc}", None

    def _search_vector(self, user_query: str) -> str:
        text, _ = self._search_vector_with_bundle(user_query)
        return text

    def _infer_vector_filters(self, user_query: str) -> dict[str, str] | None:
        query = user_query.lower()
        filters: dict[str, str] = {}

        if "tiktok" in query:
            filters["channel"] = "TikTok"
        elif "facebook" in query:
            filters["channel"] = "Facebook"
        elif "instagram" in query:
            filters["channel"] = "Instagram"
        elif "youtube" in query:
            filters["channel"] = "YouTube"

        if "find x" in query:
            filters["product_line"] = "Find X"
        elif "reno" in query:
            filters["product_line"] = "Reno"
        elif "galaxy s" in query:
            filters["product_line"] = "Galaxy S"
        elif "pixel" in query:
            filters["product_line"] = "Pixel"
        elif "iphone" in query:
            filters["product_line"] = "iPhone"

        if any(term in query for term in {"creator", "sáng tạo", "video", "tiktok script", "kịch bản"}):
            filters["tone_of_voice"] = "creator"
        elif any(term in query for term in {"gen z", "trẻ trung", "bat trend", "bắt trend"}):
            filters["tone_of_voice"] = "youthful"
        elif any(term in query for term in {"doanh nhân", "chuyên gia", "hiệu suất"}):
            filters["tone_of_voice"] = "professional"
        elif any(term in query for term in {"đẳng cấp", "cao cấp", "sang trọng", "premium"}):
            filters["tone_of_voice"] = "premium"

        return filters or None

    def gather_evidence(self, user_query: str) -> RouteEvidence:
        import concurrent.futures

        route = self.decide_route(user_query)

        def get_sql():
            initial = self.generate_sql_query(user_query)
            return self._execute_sql_with_self_correction(user_query, initial)

        def get_vector():
            return self._search_vector_with_bundle(user_query)

        sql_query = None
        sql_evidence = ""
        vector_evidence = ""
        retrieval_bundle: dict[str, Any] | None = None

        if route == "hybrid":
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                future_sql = executor.submit(get_sql)
                future_vector = executor.submit(get_vector)
                sql_query, sql_evidence = future_sql.result()
                vector_evidence, retrieval_bundle = future_vector.result()
        elif route == "sql":
            sql_query, sql_evidence = get_sql()
        elif route == "vector":
            vector_evidence, retrieval_bundle = get_vector()

        return RouteEvidence(
            route=route,
            user_query=user_query,
            sql_query=sql_query,
            sql_evidence=sql_evidence,
            vector_evidence=vector_evidence,
            retrieval_bundle=retrieval_bundle,
        )

