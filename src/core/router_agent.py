from __future__ import annotations

from dataclasses import dataclass

from src.core.llm import ModelRouterTool
from src.tools import EnterpriseDataTools
from src.vector_db import BrandKnowledgeDB


ROUTER_CONSTRAINT = (
    "Ban la mot Chuyen gia phan tich du lieu Marketing cao cap. "
    "Ban chi duoc phep suy luan dua tren schema, evidence va tai lieu da cung cap. "
    "Neu du lieu khong du, phai noi ro khong du du lieu va tuyet doi khong bia chi so."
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
            "tai lieu",
            "noi bo",
            "tone-of-voice",
            "tone of voice",
            "kich ban",
            "ká»‹ch báº£n",
            "tiktok",
            "chroma",
            "chromadb",
            "vector",
            "cam nang",
            "cáº©m nang",
            "thuong hieu",
            "thÆ°Æ¡ng hiá»‡u",
            "messaging",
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
            "ngan sach",
            "ngÃ¢n sÃ¡ch",
            "budget",
            "sqlite",
            "so lieu",
            "sá»‘ liá»‡u",
            "tai chinh",
            "tÃ i chÃ­nh",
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
                "Ban co nhiem vu phan loai yeu cau marketing vao dung mot luong duy nhat. "
                "Chi duoc tra ve dung mot tu viet thuong: vector, sql hoac hybrid.\n\n"
                f"{HYBRID_DECISION_RULES}"
            ),
            user_prompt=(
                "Hay phan loai yeu cau sau:\n"
                "- vector: guideline thuong hieu, tai lieu noi bo, messaging, style guide\n"
                "- sql: KPI, hieu qua chien dich, doanh thu, ROI, ROAS, so lieu quang cao\n"
                "- hybrid: can ket hop ca so lieu kinh doanh va tri thuc noi bo\n\n"
                f"{HYBRID_DECISION_RULES}\n\n"
                f"Yeu cau nguoi dung: {user_query}\n\n"
                "Dau ra bat buoc:"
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
                "Ban chi duoc viet dung mot cau truy van SQLite SELECT an toan cho co so du lieu marketing. "
                "Chi dung cac bang sales, marketing_campaigns, sales_performance, social_sentiment, competitor_products. "
                "Chi dung cac cot xuat hien trong schema reference duoc cung cap. "
                "Khong duoc truy van sqlite_master, sqlite_schema, metadata he thong, PRAGMA hay viet nhieu cau lenh. "
                "Luon kem ORDER BY va LIMIT."
            ),
            user_prompt=(
                f"Hay tao mot cau truy van SQLite SELECT cho yeu cau sau:\n{user_query}\n\n"
                f"Schema reference: {schema_reference}\n\n"
                "Chi tra ve dung cau SQL."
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
            return self.knowledge_db.search(
                user_query,
                n_results=3,
                score_threshold=0.45,
                where=self._infer_vector_filters(user_query),
            )
        except Exception as exc:
            return f"Khong the truy xuat evidence tu Vector DB: {exc}"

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

        if any(term in query for term in {"creator", "sÃ¡ng táº¡o", "video", "tiktok script", "ká»‹ch báº£n"}):
            filters["tone_of_voice"] = "creator"
        elif any(term in query for term in {"gen z", "tráº» trung", "bat trend", "báº¯t trend"}):
            filters["tone_of_voice"] = "youthful"
        elif any(term in query for term in {"doanh nhÃ¢n", "chuyÃªn gia", "hiá»‡u suáº¥t"}):
            filters["tone_of_voice"] = "professional"
        elif any(term in query for term in {"Ä‘áº³ng cáº¥p", "cao cáº¥p", "sang trá»ng", "premium"}):
            filters["tone_of_voice"] = "premium"

        return filters or None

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

