from __future__ import annotations

from dataclasses import dataclass

from src.obsidian.llm import ModelRouterTool
from src.tools import EnterpriseDataTools
from src.vector_db import BrandKnowledgeDB


ROUTER_CONSTRAINT = (
    "Bạn là một Chuyên gia phân tích dữ liệu Marketing cao cấp. "
    "Bạn chỉ được phép suy luận dựa trên schema, evidence và tài liệu đã cung cấp. "
    "Nếu dữ liệu không đủ, phải nói rõ không đủ dữ liệu và tuyệt đối không bịa chỉ số."
)


@dataclass
class RouteEvidence:
    route: str
    user_query: str
    sql_query: str | None
    sql_evidence: str
    vector_evidence: str

    def render_for_agents(self) -> str:
        blocks = [
            f"Luồng xử lý: {self.route}",
            f"Yêu cầu người dùng: {self.user_query}",
        ]
        if self.sql_query:
            blocks.append(f"Câu truy vấn SQL đã dùng:\n{self.sql_query}")
        if self.sql_evidence:
            blocks.append(f"Evidence từ SQL:\n{self.sql_evidence}")
        if self.vector_evidence:
            blocks.append(f"Evidence từ Vector DB:\n{self.vector_evidence}")
        return "\n\n".join(blocks)


class MarketingRouterAgent:
    def __init__(
        self,
        model_router: ModelRouterTool | None = None,
        knowledge_db: BrandKnowledgeDB | None = None,
        data_tools: EnterpriseDataTools | None = None,
    ) -> None:
        self.model_router = model_router or ModelRouterTool()
        self.knowledge_db = knowledge_db
        self.data_tools = data_tools or EnterpriseDataTools()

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
            "tài liệu",
            "nội bộ",
        }
        sql_terms = {
            "kpi",
            "roi",
            "roas",
            "ctr",
            "cr",
            "cpc",
            "campaign",
            "revenue",
            "profit",
            "ads",
            "doanh thu",
            "ngân sách",
            "ngan sach",
            "budget",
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

    def decide_route(self, user_query: str) -> str:
        response = self.model_router.complete(
            agent_name="Marketing Router Agent",
            system_prompt=(
                f"{ROUTER_CONSTRAINT} "
                "Bạn có nhiệm vụ phân loại yêu cầu marketing vào đúng một luồng duy nhất. "
                "Chỉ được trả về đúng một từ viết thường: vector, sql hoặc hybrid."
            ),
            user_prompt=(
                "Hãy phân loại yêu cầu sau:\n"
                "- vector: guideline thương hiệu, tài liệu nội bộ, messaging, style guide\n"
                "- sql: KPI, hiệu quả chiến dịch, doanh thu, ROI, ROAS, số liệu quảng cáo\n"
                "- hybrid: cần kết hợp cả số liệu kinh doanh và tri thức nội bộ\n\n"
                f"Yêu cầu người dùng: {user_query}"
            ),
            fallback_builder=lambda: self._fallback_route(user_query),
            profile="routing",
        )
        route = response.content.strip().lower()
        return route if route in {"vector", "sql", "hybrid"} else self._fallback_route(user_query)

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

    def generate_sql_query(self, user_query: str) -> str:
        schema_reference = self.data_tools.repository.schema_reference()
        response = self.model_router.complete(
            agent_name="Marketing SQL Planner",
            system_prompt=(
                f"{ROUTER_CONSTRAINT} "
                "Bạn chỉ được viết đúng một câu truy vấn SQLite SELECT an toàn cho cơ sở dữ liệu marketing. "
                "Chỉ dùng các bảng sales, marketing_campaigns, sales_performance, social_sentiment, competitor_products. "
                "Chỉ dùng các cột xuất hiện trong schema reference được cung cấp. "
                "Không được truy vấn sqlite_master, sqlite_schema, metadata hệ thống, PRAGMA hay viết nhiều câu lệnh. "
                "Luôn kèm ORDER BY và LIMIT."
            ),
            user_prompt=(
                f"Hãy tạo một câu truy vấn SQLite SELECT cho yêu cầu sau:\n{user_query}\n\n"
                f"Schema reference: {schema_reference}\n\n"
                "Chỉ trả về đúng câu SQL."
            ),
            fallback_builder=lambda: self._fallback_sql_query(user_query),
            profile="coding",
        )
        sql_query = response.content.strip().strip("`")
        if sql_query.lower().startswith("sql"):
            sql_query = sql_query.split("\n", 1)[-1].strip()
        return sql_query or self._fallback_sql_query(user_query)

    def _search_vector(self, user_query: str) -> str:
        try:
            if self.knowledge_db is None:
                self.knowledge_db = BrandKnowledgeDB()
            if self.knowledge_db.count() == 0:
                self.knowledge_db.index_brand_files()
            return self.knowledge_db.search(user_query, n_results=5)
        except Exception as exc:
            return f"Không thể truy xuất evidence từ Vector DB: {exc}"

    def gather_evidence(self, user_query: str) -> RouteEvidence:
        route = self.decide_route(user_query)
        sql_query = None
        sql_evidence = ""
        vector_evidence = ""

        if route in {"sql", "hybrid"}:
            sql_query = self.generate_sql_query(user_query)
            sql_evidence = self.data_tools.query_marketing_db(sql_query)

        if route in {"vector", "hybrid"}:
            vector_evidence = self._search_vector(user_query)

        return RouteEvidence(
            route=route,
            user_query=user_query,
            sql_query=sql_query,
            sql_evidence=sql_evidence,
            vector_evidence=vector_evidence,
        )
