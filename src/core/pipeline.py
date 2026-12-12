from __future__ import annotations

import asyncio
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import load_pipeline_settings, setup_logging
from src.memory import count_signals_for_run, log_run, write_signal
from src.observability.tracer import JSONLTraceLogger, PipelineTraceRecord
from src.rag.context_budget import estimate_tokens
from src.core.agents import MarketingAgents
from src.core.knowledge import MarketingDomainIntelligenceLayer
from src.core.metrics import MetricsTool
from src.core.prompts import PromptRegistry
from src.core.router_agent import MarketingRouterAgent
from src.core.reporting import ReportExportTool
from src.core.repository import DatabaseTool
from src.core.schemas import AgentLogEntry, AgentStatus, ArtifactPayload, PipelineState
from src.core.sql_scope import resolve_sales_scope, scoped_sales_snapshot
from src.core.llm import LLMResponse, ModelRouterTool
from src.core.tool_registry import ToolRegistry, build_default_tool_registry
from src.core.fallbacks import (
    get_campaign_performance_fallback,
    get_creative_researcher_fallback,
    get_data_analyst_fallback,
    get_insight_synthesizer_fallback,
    get_market_research_fallback,
    get_product_strategy_fallback,
)
from src.core.search import DDGSSearchTool
from src.runtime_data import build_signal_fallback_entries
from src.tools import EnterpriseDataTools

# Refactored modular imports
from src.core.utils.string_cleaner import clean_display_text, format_chat_response, normalize_text
from src.core.utils.dashboard_builder import build_dashboard, build_chart_artifact, build_document_artifact
from src.core.utils.state_manager import PipelineStateManager
from src.rag.runtime_adapter import RetrievalGateway

logger = setup_logging("core_pipeline")


class CorePipelineService:
    def __init__(
        self,
        repository: DatabaseTool | None = None,
        knowledge_db: Any | None = None,
        memory_db_path: str | Path | None = None,
        knowledge_layer: MarketingDomainIntelligenceLayer | None = None,
        prompt_registry: PromptRegistry | None = None,
        tool_registry: ToolRegistry | None = None,
        retrieval_gateway: RetrievalGateway | None = None,
        rag_v2_enabled: bool | None = None,
    ) -> None:
        self.repository = repository or DatabaseTool()
        self.memory_db_path = str(memory_db_path) if memory_db_path else None
        self.knowledge_layer = knowledge_layer or MarketingDomainIntelligenceLayer()
        self.prompt_registry = prompt_registry or PromptRegistry()
        self.metrics_tool = MetricsTool(knowledge_layer=self.knowledge_layer)
        self.router = ModelRouterTool()
        self.search_tool = DDGSSearchTool()
        self.report_exporter = ReportExportTool()
        self.settings = load_pipeline_settings()
        self.router_agent = MarketingRouterAgent(
            model_router=self.router,
            knowledge_db=knowledge_db,
            data_tools=EnterpriseDataTools(db_path=str(self.repository.db_path)),
            prompt_registry=self.prompt_registry,
            knowledge_layer=self.knowledge_layer,
        )
        self.retrieval_gateway = retrieval_gateway or RetrievalGateway(
            rag_v2_enabled=rag_v2_enabled,
            settings=self.settings,
            knowledge_layer=self.knowledge_layer,
            legacy_vector_db_getter=self.router_agent._get_or_init_knowledge_db,
        )
        self.tool_registry = tool_registry or build_default_tool_registry(
            repository=self.repository,
            knowledge_layer=self.knowledge_layer,
            search_tool=self.search_tool,
            metrics_tool=self.metrics_tool,
            report_exporter=self.report_exporter,
            data_tools_getter=lambda: self.router_agent.data_tools,
            vector_db_getter=self.router_agent._get_or_init_knowledge_db,
            retrieval_gateway=self.retrieval_gateway,
        )
        self.router_agent.retrieval_gateway = self.retrieval_gateway
        self.router_agent.tool_registry = self.tool_registry
        self.agents = MarketingAgents(
            self.router,
            prompt_registry=self.prompt_registry,
            knowledge_layer=self.knowledge_layer,
            settings=self.settings,
        )
        self.lock = threading.Lock()
        self.state_manager = PipelineStateManager(self.repository)
        self.trace_logger = JSONLTraceLogger(trace_dir=self.repository.processed_dir / "traces")

    def update_runtime_settings(self, changes: dict[str, Any]) -> None:
        with self.lock:
            if self.state.status == "RUNNING":
                raise RuntimeError("Settings cannot change while the pipeline is running.")
            if "mock_mode" in changes:
                self.router.mock_mode = bool(changes["mock_mode"])
            retrieval = self.settings["retrieval"]
            if "rag_v2_enabled" in changes:
                retrieval["rag_v2_enabled"] = bool(changes["rag_v2_enabled"])
                self.retrieval_gateway.set_enabled(retrieval["rag_v2_enabled"])
            if "retrieval_mode" in changes:
                retrieval["retrieval_mode"] = changes["retrieval_mode"]
            if "top_k" in changes:
                retrieval["final_top_k"] = changes["top_k"]
            for field in ("default_language", "market_topic"):
                if field in changes:
                    self.settings["pipeline"][field] = changes[field]

    @property
    def state(self) -> PipelineState:
        return self.state_manager.state

    @state.setter
    def state(self, value: PipelineState) -> None:
        self.state_manager.state = value

    @property
    def agent_logs(self) -> list[AgentLogEntry]:
        return self.state_manager.agent_logs

    @agent_logs.setter
    def agent_logs(self, value: list[AgentLogEntry]) -> None:
        self.state_manager.agent_logs = value

    def _log_agent(self, run_id: str, agent_name: str, status: str, message: str) -> None:
        self.state_manager.log_agent(run_id, agent_name, status, message)

    def _set_agent_status(self, name: str, status: str, **kwargs: Any) -> None:
        self.state_manager.set_agent_status(name, status, **kwargs)

    def _log_reasoning(self, run_id: str, agent_name: str, reasoning_content: str | None) -> None:
        if reasoning_content:
            self.state_manager.log_agent(run_id, agent_name, "reasoning", reasoning_content)

    def get_status(self) -> PipelineState:
        return self.state_manager.get_status()

    def get_agent_logs(self, run_id: str | None = None) -> list[dict[str, Any]]:
        return self.state_manager.get_agent_logs(run_id)

    def get_dashboard_data(self, run_id: str | None = None) -> dict[str, Any]:
        return self.state_manager.get_dashboard_data(run_id)

    def get_run_history(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.state_manager.get_run_history(limit)

    def _ensure_signal_updates(self, report_content: str, run_id: str) -> int:
        recent_count = count_signals_for_run(
            run_id=run_id,
            minutes=self.settings["pipeline"]["signal_recent_window_minutes"],
            db_path=self.memory_db_path,
        )
        if recent_count >= 3:
            return recent_count

        success_count = 0
        for entry in build_signal_fallback_entries(report_content, db_path=self.repository.db_path):
            result = write_signal(
                insight_type=entry["insight_type"],
                learning_content=entry["learning_content"],
                run_id=run_id,
                db_path=self.memory_db_path,
            )
            if "✔" in result or "✅" in result:
                success_count += 1
        return success_count

    @staticmethod
    def _evidence_is_empty(evidence: Any) -> bool:
        sql_empty = not (evidence.sql_evidence or "").strip()
        vector_empty = not (evidence.vector_evidence or "").strip()
        if evidence.route == "sql":
            return sql_empty
        if evidence.route == "vector":
            return vector_empty
        return sql_empty and vector_empty

    def _relax_query(self, original_query: str, attempt: int, route: str) -> str:
        relaxation_hints = [
            "Remove specific product names or date filters and use broader category terms.",
            "Use the most generic Vietnamese or English marketing keywords only.",
            "Simplify to a single broad noun (e.g., 'doanh thu', 'campaign', 'brand').",
        ]
        hint = relaxation_hints[min(attempt, len(relaxation_hints) - 1)]
        system_prompt, user_prompt, tpl = self.prompt_registry.render(
            "query_relaxation",
            original_query=original_query,
            route=route,
            hint=hint,
        )
        response = self.router.complete(
            agent_name="Query Relaxation Helper",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            fallback_builder=lambda: original_query,
            profile="routing",
            task_type=tpl.task,  # type: ignore[arg-type]
            prompt_version=tpl.version,
        )
        relaxed = response.content.strip()
        return relaxed if len(relaxed) > 3 else original_query

    def _gather_evidence_with_retry(
        self,
        active_query: str,
        run_id: str,
        max_retries: int = 3,
    ) -> Any:
        from src.core.router_agent import RouteEvidence
        current_query = active_query
        route_evidence: RouteEvidence | None = None

        for attempt in range(max_retries + 1):
            route_evidence = self.router_agent.gather_evidence(current_query)
            if not self._evidence_is_empty(route_evidence):
                if attempt > 0:
                    logger.info("Evidence retrieval succeeded on retry %d with relaxed query: '%s'", attempt, current_query)
                return route_evidence

            if attempt < max_retries:
                logger.warning("Evidence empty on attempt %d/%d for query '%s' (route=%s). Relaxing query.", attempt + 1, max_retries + 1, current_query, route_evidence.route)
                self._log_agent(run_id, "Router Agent", "reasoning", f"Evidence empty on attempt {attempt + 1}. Relaxing query for retry.")
                current_query = self._relax_query(active_query, attempt, route_evidence.route)
            else:
                logger.warning("Evidence still empty after %d attempts. Proceeding with static fallbacks.", max_retries + 1)
                self._log_agent(run_id, "Router Agent", "reasoning", f"Evidence empty after {max_retries + 1} attempts. Activating static fallbacks.")

        return route_evidence

    def _needs_web_search(self, user_query: str, route: str) -> bool:
        normalized = normalize_text(user_query)
        market_keywords = ("trend", "xu hướng", "xu huong", "thị trường", "thi truong", "insight", "đối thủ", "doi thu", "cạnh tranh", "canh tranh", "benchmark", "market", "ngành", "nganh")
        return route in {"sql", "hybrid"} or any(keyword in normalized for keyword in market_keywords)

    def _detect_artifact_request(self, user_query: str) -> str | None:
        normalized = normalize_text(user_query)
        chart_keywords = ("biểu đồ", "bieu do", "chart", "dashboard", "visual", "trực quan", "truc quan", "bảng số liệu", "bang so lieu", "xuất bảng", "xuat bang")
        document_keywords = ("brief", "kịch bản", "kich ban", "script", "tài liệu", "tai lieu", "document", "bản thảo", "ban thao", "proposal")
        if any(keyword in normalized for keyword in chart_keywords):
            return "chart"
        if any(keyword in normalized for keyword in document_keywords):
            return "document"
        return None

    _COMPLEX_SIGNALS = frozenset(["brief", "concept", "strategy", "campaign idea", "report", "hooks", "creative", "swot", "tổng hợp", "chiến lược", "comprehensive", "multi-agent", "toàn diện", "action plan", "marketing plan", "content calendar", "messaging framework", "guideline", "brand guideline", "playbook", "cẩm nang", "cam nang", "messaging", "gợi ý", "goi y", "tone of voice"])
    _SIMPLE_SIGNALS = frozenset(["list", "show", "get", "check", "lookup", "liệt kê", "hiển thị", "tra cứu", "kiểm tra", "bao nhiêu", "how many", "what is", "which", "top", "best", "worst", "doanh thu", "revenue", "roi", "roas", "kpi", "conversion", "units sold", "asp", "aov", "tính"])
    _KPI_SIGNALS = frozenset(["kpi", "aov", "asp", "ctr", "cpc", "roas", "roi", "cpa", "cac", "doanh thu", "revenue", "ngân sách", "ngan sach", "budget", "lợi nhuận", "loi nhuan", "profit", "sản lượng", "san luong", "units", "conversion"])

    @classmethod
    def _is_kpi_query(cls, user_query: str) -> bool:
        q = (user_query or "").lower()
        return any(sig in q for sig in cls._KPI_SIGNALS)

    @staticmethod
    def _detect_out_of_range_temporal_query(user_query: str, snapshot: dict[str, Any]) -> dict[str, Any] | None:
        import re

        q = (user_query or "").strip()
        years = [int(y) for y in re.findall(r"\b(20\d{2})\b", q)]
        if not years:
            return None

        sales_dates = [str(r.get("launch_date") or "")[:10] for r in (snapshot.get("sales") or []) if r.get("launch_date")]
        perf_months = [str(r.get("month_period") or "")[:7] for r in (snapshot.get("sales_performance") or []) if r.get("month_period")]
        all_dates = [d for d in sales_dates if len(d) >= 4]
        min_date = min(all_dates) if all_dates else (f"{min(perf_months)}-01" if perf_months else "2024-07-20")
        max_date = max(all_dates) if all_dates else (f"{max(perf_months)}-28" if perf_months else "2026-07-06")
        if perf_months:
            max_perf = max(perf_months) + "-31"
            if max_perf > max_date:
                max_date = max(perf_months) + "-28"

        min_year = int(min_date[:4])
        max_year = int(max_date[:4])
        max_month = int(max_date[5:7]) if len(max_date) >= 7 else 12

        q_match = re.search(r"(?:quý|quy|q)\s*([1-4])", q, flags=re.IGNORECASE)
        req_quarter = int(q_match.group(1)) if q_match else None

        for yr in years:
            out_of_range = yr < min_year or yr > max_year
            if not out_of_range and yr == max_year and req_quarter is not None:
                quarter_start_month = (req_quarter - 1) * 3 + 1
                if quarter_start_month > max_month:
                    out_of_range = True
            if out_of_range:
                label = f"quý {req_quarter} năm {yr}" if req_quarter else f"năm {yr}"
                return {
                    "status": "INSUFFICIENT_EVIDENCE",
                    "can_answer": False,
                    "reason_codes": ["TEMPORAL_OUT_OF_DATA_RANGE"],
                    "missing_information": [
                        f"Không có dữ liệu doanh thu cho {label}. Dữ liệu bán hàng hiện có chỉ phủ từ {min_date} đến {max_date}."
                    ],
                    "recommended_next_action": f"Vui lòng đặt câu hỏi trong khoảng thời gian có dữ liệu ({min_date} đến {max_date}) hoặc nạp bổ sung dữ liệu cho {label}.",
                }
        return None

    def _is_simple_lookup(self, user_query: str) -> bool:
        q = user_query.lower().strip()
        if len(q) < 20:
            return True
        if any(sig in q for sig in self._COMPLEX_SIGNALS):
            return False
        if any(sig in q for sig in self._SIMPLE_SIGNALS):
            return True
        return False

    def _build_agent_scoped_inputs(
        self,
        *,
        active_query: str,
        route_evidence: Any,
        domain_context: dict[str, Any],
        base_routed_context: str,
        is_fast_track: bool,
        agent_names: list[str],
    ) -> tuple[dict[str, str], dict[str, list[str]], list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None]:
        """Build per-agent budgeted evidence contexts when RetrievalGateway runs RAG v2."""
        scoped_contexts = {name: base_routed_context for name in agent_names}
        scoped_citation_ids: dict[str, list[str]] = {name: [] for name in agent_names}

        bundle = getattr(route_evidence, "retrieval_bundle", None)
        if not isinstance(bundle, dict) or bundle.get("engine") != "rag_v2":
            return scoped_contexts, scoped_citation_ids, [], None, None

        dedup_citations: dict[str, dict[str, Any]] = {}
        for c in bundle.get("citations") or []:
            cid = str(c.get("citation_id") or "")
            if cid:
                dedup_citations[cid] = c

        abstention = dict(bundle["abstention"]) if isinstance(bundle.get("abstention"), dict) else None
        trace = dict(bundle["retrieval_trace"]) if isinstance(bundle.get("retrieval_trace"), dict) else None

        # Honor Hybrid SQL/Metrics Preservation: never block valid SQL/Metrics on hybrid/sql routes
        has_sql_data = route_evidence.route in {"sql", "hybrid"} and bool((route_evidence.sql_evidence or "").strip())
        if abstention is not None and not abstention.get("can_answer", True) and has_sql_data:
            abstention["hybrid_sql_preserved"] = True
            abstention["scope"] = "rag_knowledge_only"
            abstention["can_answer_quantitative"] = True

        for name in agent_names:
            agent_bundle = self.retrieval_gateway.retrieve_for_agent(
                name,
                active_query,
                is_simple_lookup=is_fast_track,
            )
            cids = [str(c.get("citation_id") or "") for c in agent_bundle.citations if c.get("citation_id")]
            scoped_citation_ids[name] = cids
            for c in agent_bundle.citations:
                cid = str(c.get("citation_id") or "")
                if cid and cid not in dedup_citations:
                    dedup_citations[cid] = c

            if agent_bundle.formatted_context:
                sql_block = f"Evidence tu SQL:\n{route_evidence.sql_evidence}\n\n" if route_evidence.sql_evidence else ""
                scoped_contexts[name] = (
                    f"Luong xu ly: {route_evidence.route}\n"
                    f"Yeu cau nguoi dung: {route_evidence.user_query}\n\n"
                    f"{sql_block}"
                    f"Evidence tri thuc RAG v2 ({name}, ~{agent_bundle.estimated_tokens} tokens):\n"
                    f"{agent_bundle.formatted_context}\n\n"
                    f"Domain Intelligence Context:\n{domain_context['prompt_block']}"
                )

        sorted_citations = sorted(
            dedup_citations.values(),
            key=lambda c: (
                0 if str(c.get("source_id") or "") != "knowledge_registry" else 1,
                int(c.get("retrieval_rank") or 999),
                str(c.get("citation_id") or ""),
            ),
        )[:10]

        return scoped_contexts, scoped_citation_ids, sorted_citations, abstention, trace

    async def _run_parallel_strategy_agents(
        self,
        metrics: dict[str, Any],
        active_query: str,
        search_results: list[dict[str, Any]],
        routed_context: str,
        domain_context: dict[str, Any] | None = None,
        scoped_contexts: dict[str, str] | None = None,
        scoped_citation_ids: dict[str, list[str]] | None = None,
        abstention_status: str | None = None,
    ) -> tuple[Any, Any, Any, Any, Any]:
        ctxs = scoped_contexts or {}
        cits = scoped_citation_ids or {}
        task_data = asyncio.to_thread(
            self.agents.run_data_analyst,
            metrics,
            ctxs.get("Data Analyst Agent", routed_context),
            domain_context,
            cits.get("Data Analyst Agent"),
            abstention_status,
        )
        task_market = asyncio.to_thread(
            self.agents.run_market_research,
            active_query,
            search_results,
            ctxs.get("Market Research Agent", routed_context),
            cits.get("Market Research Agent"),
            abstention_status,
        )
        task_campaign = asyncio.to_thread(
            self.agents.run_campaign_performance,
            metrics,
            ctxs.get("Campaign Performance Agent", routed_context),
            cits.get("Campaign Performance Agent"),
            abstention_status,
        )
        task_product = asyncio.to_thread(
            self.agents.run_product_strategy,
            metrics,
            ctxs.get("Product Strategy Agent", routed_context),
            cits.get("Product Strategy Agent"),
            abstention_status,
        )
        task_creative = asyncio.to_thread(
            self.agents.run_creative_researcher,
            active_query,
            search_results,
            ctxs.get("Creative Researcher Agent", routed_context),
            domain_context,
            cits.get("Creative Researcher Agent"),
            abstention_status,
        )
        results = await asyncio.gather(
            task_data, task_market, task_campaign, task_product, task_creative, return_exceptions=True
        )
        fallback_builders = [
            lambda: get_data_analyst_fallback(metrics),
            lambda: get_market_research_fallback(search_results),
            lambda: get_campaign_performance_fallback(metrics),
            lambda: get_product_strategy_fallback(metrics),
            lambda: get_creative_researcher_fallback(search_results),
        ]
        safe_results: list[LLMResponse] = []
        for idx, res in enumerate(results):
            if isinstance(res, BaseException):
                logger.warning("Parallel strategy agent #%d raised exception: %s", idx, res)
                safe_results.append(
                    LLMResponse(
                        content=fallback_builders[idx](),
                        provider="fallback",
                        model="exception-fallback",
                        latency_ms=0,
                        used_mock=True,
                        error=str(res),
                    )
                )
            else:
                safe_results.append(res)
        return tuple(safe_results)  # type: ignore[return-value]

    def _init_run_state(self, run_id: str) -> None:
        self.agent_logs = [entry for entry in self.agent_logs if entry.run_id != run_id]
        self.state = PipelineState(
            run_id=run_id,
            status="RUNNING",
            started_at=datetime.utcnow(),
            agent_status=[AgentStatus(name=name, status="pending") for name in self.agents.AGENT_SEQUENCE],
            route_trace={},
            response_markdown=None,
            artifact=None,
        )
        self.state_manager.save_state()

    def run_pipeline_async(
        self,
        user_query: str | None = None,
        *,
        analysis_mode: str = "auto",
        data_source: str = "auto",
        request_id: str | None = None,
    ) -> dict[str, str]:
        with self.lock:
            if self.state.status == "RUNNING":
                raise RuntimeError("Pipeline is already running.")
            run_id = uuid.uuid4().hex[:8]
            self._init_run_state(run_id)
            thread = threading.Thread(
                target=self.run_pipeline_sync,
                args=(run_id, user_query, True),
                kwargs={
                    "analysis_mode": analysis_mode,
                    "data_source": data_source,
                    "request_id": request_id,
                },
                daemon=True,
            )
            thread.start()
            return {"run_id": run_id, "status": "queued"}

    def run_pipeline_sync(
        self,
        run_id: str | None = None,
        user_query: str | None = None,
        _state_initialized: bool = False,
        *,
        analysis_mode: str = "auto",
        data_source: str = "auto",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            run_id = run_id or uuid.uuid4().hex[:8]
            if not _state_initialized:
                if self.state.status == "RUNNING":
                    raise RuntimeError("Pipeline is already running.")
                self._init_run_state(run_id)

        started = time.perf_counter()
        tool_log_start = len(self.tool_registry.execution_log)
        try:
            snapshot = self.repository.load_snapshot()
            market_topic = self.settings["pipeline"]["market_topic"]
            active_query = (user_query or "").strip() or market_topic
            route_evidence = self._gather_evidence_with_retry(active_query, run_id)
            if data_source in {"sql", "vector", "hybrid"} and route_evidence.route != data_source:
                if data_source == "sql":
                    sql_q = route_evidence.sql_query or self.router_agent.generate_sql_query(active_query)
                    sql_q, sql_ev = self.router_agent._execute_sql_with_self_correction(active_query, sql_q)
                    route_evidence.route = "sql"
                    route_evidence.sql_query = sql_q
                    route_evidence.sql_evidence = sql_ev
                    route_evidence.vector_evidence = ""
                elif data_source == "vector":
                    vec_ev, vec_bundle = self.router_agent._search_vector_with_bundle(active_query)
                    route_evidence.route = "vector"
                    route_evidence.vector_evidence = vec_ev
                    route_evidence.retrieval_bundle = vec_bundle
                elif data_source == "hybrid":
                    if not (route_evidence.sql_evidence or "").strip():
                        sql_q = self.router_agent.generate_sql_query(active_query)
                        sql_q, sql_ev = self.router_agent._execute_sql_with_self_correction(active_query, sql_q)
                        route_evidence.sql_query = sql_q
                        route_evidence.sql_evidence = sql_ev
                    if not (route_evidence.vector_evidence or "").strip():
                        vec_ev, vec_bundle = self.router_agent._search_vector_with_bundle(active_query)
                        route_evidence.vector_evidence = vec_ev
                        route_evidence.retrieval_bundle = vec_bundle
                    route_evidence.route = "hybrid"
            sales_scope = None
            scope_rows: list[dict[str, Any]] = []
            scoped_sql_params: tuple[str, ...] = ()
            metrics_snapshot = snapshot
            if route_evidence.route in {"sql", "hybrid"} and self._is_kpi_query(active_query):
                sales_scope = resolve_sales_scope(active_query, snapshot.get("sales") or [])
            if sales_scope is not None:
                scoped_sql, scoped_sql_params = sales_scope.select()
                scope_rows = self.repository.fetch_rows(scoped_sql, scoped_sql_params)
                metrics_snapshot = scoped_sales_snapshot(scope_rows, snapshot.get("campaigns") or [])
                route_evidence.sql_query = scoped_sql
            metrics_res = self.tool_registry.execute("compute_metrics", {"snapshot": metrics_snapshot})
            metrics = metrics_res.data if metrics_res.ok and isinstance(metrics_res.data, dict) else self.metrics_tool.compute(metrics_snapshot)
            self.tool_registry.execute(
                "evaluate_formula",
                {
                    "formula_id": "formula.asp",
                    "variables": {"revenue": metrics.get("revenue"), "units_sold": metrics.get("units_sold")},
                },
            )
            if sales_scope is not None:
                metrics["profit"] = metrics["revenue_minus_budget_proxy"] = None
                asp_display = f"{metrics['ASP']:,.0f} VND" if metrics["ASP"] is not None else "N/A"
                route_evidence.sql_evidence = (
                    f"### Kết quả SQLite theo phạm vi {sales_scope.describe()}\n"
                    f"- Số dòng bán hàng: {len(scope_rows):,}.\n"
                    f"- Doanh thu: {metrics['revenue']:,.0f} VND.\n"
                    f"- Số máy bán: {metrics['units_sold']:,}.\n"
                    f"- ASP: {asp_display}.\n"
                    "- AOV không khả dụng do thiếu order_id. Ngân sách, ROAS, ROI và lợi nhuận "
                    "cần dữ liệu chi phí hoặc phân bổ tương ứng với phạm vi."
                )
            artifact_type = self._detect_artifact_request(active_query)

            search_results: list[dict[str, Any]] = []
            if self._needs_web_search(active_query, route_evidence.route):
                search_res = self.tool_registry.execute("web_search", {"query": active_query, "max_results": 5})
                search_results = search_res.data if search_res.ok and isinstance(search_res.data, list) else self.search_tool.search(active_query)

            if analysis_mode == "fast":
                is_fast_track = True
            elif analysis_mode == "full":
                is_fast_track = False
            else:
                is_fast_track = self._is_simple_lookup(active_query)
            domain_context = self.knowledge_layer.build_runtime_domain_context(
                active_query,
                metrics,
                is_simple_lookup=is_fast_track,
                has_external_evidence=bool(search_results),
            )
            routed_context = f"{route_evidence.render_for_agents()}\n\nDomain Intelligence Context:\n{domain_context['prompt_block']}"
            scoped_contexts, scoped_citation_ids, run_citations, run_abstention, run_retrieval_trace = (
                self._build_agent_scoped_inputs(
                    active_query=active_query,
                    route_evidence=route_evidence,
                    domain_context=domain_context,
                    base_routed_context=routed_context,
                    is_fast_track=is_fast_track,
                    agent_names=self.agents.AGENT_SEQUENCE,
                )
            )
            abstention_status_str = run_abstention.get("status") if isinstance(run_abstention, dict) else None
            domain_trace_summary = {
                "primary_domain": domain_context["primary_domain"],
                "unsupported_requested_metrics": [m["knowledge_id"] for m in domain_context["unsupported_requested_metrics"]],
                "applicable_decision_rules": [r["knowledge_id"] for r in domain_context["applicable_decision_rules"]],
                "applicable_frameworks": [fw["knowledge_id"] for fw in domain_context["applicable_frameworks"]],
                "omitted_frameworks": domain_context["omitted_frameworks"],
                "benchmark_guardrail": domain_context["benchmark_guardrail"],
            }
            self.state.route_trace = {
                "route": route_evidence.route,
                "user_query": route_evidence.user_query,
                "sql_query": route_evidence.sql_query,
                "sql_evidence": route_evidence.sql_evidence,
                "vector_evidence": route_evidence.vector_evidence,
                "domain_context": domain_trace_summary,
                "tool_executions": self.tool_registry.execution_log[tool_log_start:],
                "retrieval_engine": "rag_v2" if run_retrieval_trace is not None else "rag_v1",
            }
            if sales_scope is not None:
                self.state.route_trace["sql_scope"] = {
                    "description": sales_scope.describe(),
                    "parameters": list(scoped_sql_params),
                    "sales_rows": len(scope_rows),
                }
            self.state.citations = run_citations
            self.state.abstention = run_abstention
            self.state.retrieval_trace = run_retrieval_trace
            self.state_manager.save_state()

            outputs: dict[str, str] = {}
            structured_outputs: dict[str, dict[str, Any]] = {}
            outputs["Router Agent"] = routed_context
            self._log_agent(run_id, "Router Agent", "completed", routed_context)

            if is_fast_track:
                logger.info("Fast-track mode: routing '%s' to Data Analyst Agent only.", active_query[:80])
                self._log_agent(run_id, "Pipeline", "reasoning", "Query classified as simple lookup — fast-track via Data Analyst Agent only.")
                self._set_agent_status("Data Analyst Agent", "running")
                try:
                    data_result = self.agents.run_data_analyst(
                        metrics,
                        scoped_contexts.get("Data Analyst Agent", routed_context),
                        domain_context=domain_context,
                        agent_citations=scoped_citation_ids.get("Data Analyst Agent"),
                        abstention_status=abstention_status_str,
                    )
                except Exception as exc:
                    logger.warning("Fast-track Data Analyst Agent failed: %s", exc)
                    data_result = LLMResponse(
                        content=get_data_analyst_fallback(metrics),
                        provider="fallback",
                        model="exception-fallback",
                        latency_ms=0,
                        used_mock=True,
                        error=str(exc),
                    )
                outputs["Data Analyst Agent"] = data_result.content
                if isinstance(data_result.structured_data, dict):
                    structured_outputs["Data Analyst Agent"] = data_result.structured_data
                agent_state = "failed" if data_result.error and data_result.model == "exception-fallback" else "completed"
                self._set_agent_status(
                    "Data Analyst Agent",
                    agent_state,
                    summary=data_result.content[:180],
                    provider=data_result.provider,
                    model=data_result.model,
                    latency_ms=data_result.latency_ms,
                    error=data_result.error,
                    structured_data=data_result.structured_data,
                    prompt_version=data_result.prompt_version,
                    attempts=data_result.attempts,
                    error_type=data_result.error_type,
                )
                self._log_agent(run_id, "Data Analyst Agent", agent_state, outputs["Data Analyst Agent"])
                self._log_reasoning(run_id, "Data Analyst Agent", data_result.reasoning_content)
                for skipped_name in ["Market Research Agent", "Campaign Performance Agent", "Product Strategy Agent", "Creative Researcher Agent", "Insight Synthesizer Agent"]:
                    outputs[skipped_name] = ""
                    self._set_agent_status(skipped_name, "skipped")
            elif route_evidence.route == "vector" and not self._is_kpi_query(active_query):
                for skipped_name in ["Data Analyst Agent", "Market Research Agent", "Campaign Performance Agent", "Product Strategy Agent"]:
                    outputs[skipped_name] = ""
                    self._set_agent_status(skipped_name, "skipped")

                self._set_agent_status("Creative Researcher Agent", "running")
                try:
                    creative_result = self.agents.run_creative_researcher(
                        active_query,
                        search_results,
                        scoped_contexts.get("Creative Researcher Agent", routed_context),
                        domain_context=domain_context,
                        agent_citations=scoped_citation_ids.get("Creative Researcher Agent"),
                        abstention_status=abstention_status_str,
                        route="vector",
                        is_kpi_query=False,
                    )
                except Exception as exc:
                    logger.warning("Vector Creative Researcher Agent failed: %s", exc)
                    creative_result = LLMResponse(
                        content=get_creative_researcher_fallback(search_results),
                        provider="fallback",
                        model="exception-fallback",
                        latency_ms=0,
                        used_mock=True,
                        error=str(exc),
                    )
                outputs["Creative Researcher Agent"] = creative_result.content
                if isinstance(creative_result.structured_data, dict):
                    structured_outputs["Creative Researcher Agent"] = creative_result.structured_data
                c_status = "failed" if creative_result.error and creative_result.model == "exception-fallback" else "completed"
                self._set_agent_status(
                    "Creative Researcher Agent",
                    c_status,
                    summary=creative_result.content[:180],
                    provider=creative_result.provider,
                    model=creative_result.model,
                    latency_ms=creative_result.latency_ms,
                    error=creative_result.error,
                    structured_data=creative_result.structured_data,
                    prompt_version=creative_result.prompt_version,
                    attempts=creative_result.attempts,
                    error_type=creative_result.error_type,
                )
                self._log_agent(run_id, "Creative Researcher Agent", c_status, outputs["Creative Researcher Agent"])
                self._log_reasoning(run_id, "Creative Researcher Agent", creative_result.reasoning_content)

                self._set_agent_status("Insight Synthesizer Agent", "running")
                try:
                    insight_result = self.agents.run_insight_synthesizer(
                        metrics,
                        "",
                        "",
                        "",
                        "",
                        outputs["Creative Researcher Agent"],
                        routed_context=scoped_contexts.get("Insight Synthesizer Agent", routed_context),
                        domain_context=domain_context,
                        agent_citations=scoped_citation_ids.get("Insight Synthesizer Agent"),
                        abstention_status=abstention_status_str,
                        route="vector",
                        is_kpi_query=False,
                        user_query=active_query,
                    )
                except Exception as exc:
                    logger.warning("Vector Insight Synthesizer Agent failed: %s", exc)
                    insight_result = LLMResponse(
                        content=outputs["Creative Researcher Agent"] or get_insight_synthesizer_fallback(metrics),
                        provider="fallback",
                        model="exception-fallback",
                        latency_ms=0,
                        used_mock=True,
                        error=str(exc),
                    )
                outputs["Insight Synthesizer Agent"] = insight_result.content
                if isinstance(insight_result.structured_data, dict):
                    structured_outputs["Insight Synthesizer Agent"] = insight_result.structured_data
                i_status = "failed" if insight_result.error and insight_result.model == "exception-fallback" else "completed"
                self._set_agent_status(
                    "Insight Synthesizer Agent",
                    i_status,
                    summary=insight_result.content[:180],
                    provider=insight_result.provider,
                    model=insight_result.model,
                    latency_ms=insight_result.latency_ms,
                    error=insight_result.error,
                    structured_data=insight_result.structured_data,
                    prompt_version=insight_result.prompt_version,
                    attempts=insight_result.attempts,
                    error_type=insight_result.error_type,
                )
                self._log_agent(run_id, "Insight Synthesizer Agent", i_status, outputs["Insight Synthesizer Agent"])
                self._log_reasoning(run_id, "Insight Synthesizer Agent", insight_result.reasoning_content)
            else:
                self._set_agent_status("Data Analyst Agent", "running")
                self._set_agent_status("Market Research Agent", "running")
                self._set_agent_status("Campaign Performance Agent", "running")
                self._set_agent_status("Product Strategy Agent", "running")
                self._set_agent_status("Creative Researcher Agent", "running")
                data_result, research_result, campaign_result, product_result, creative_result = asyncio.run(
                    self._run_parallel_strategy_agents(
                        metrics=metrics,
                        active_query=active_query,
                        search_results=search_results,
                        routed_context=routed_context,
                        domain_context=domain_context,
                        scoped_contexts=scoped_contexts,
                        scoped_citation_ids=scoped_citation_ids,
                        abstention_status=abstention_status_str,
                    )
                )
                for agent_label, res_obj in [
                    ("Data Analyst Agent", data_result),
                    ("Market Research Agent", research_result),
                    ("Campaign Performance Agent", campaign_result),
                    ("Product Strategy Agent", product_result),
                    ("Creative Researcher Agent", creative_result),
                ]:
                    outputs[agent_label] = res_obj.content
                    if isinstance(res_obj.structured_data, dict):
                        structured_outputs[agent_label] = res_obj.structured_data
                    a_status = "failed" if res_obj.error and res_obj.model == "exception-fallback" else "completed"
                    self._set_agent_status(
                        agent_label,
                        a_status,
                        summary=res_obj.content[:180],
                        provider=res_obj.provider,
                        model=res_obj.model,
                        latency_ms=res_obj.latency_ms,
                        error=res_obj.error,
                        structured_data=res_obj.structured_data,
                        prompt_version=res_obj.prompt_version,
                        attempts=res_obj.attempts,
                        error_type=res_obj.error_type,
                    )
                    self._log_agent(run_id, agent_label, a_status, outputs[agent_label])
                    self._log_reasoning(run_id, agent_label, res_obj.reasoning_content)

                self._set_agent_status("Insight Synthesizer Agent", "running")
                try:
                    insight_result = self.agents.run_insight_synthesizer(
                        metrics,
                        outputs["Data Analyst Agent"],
                        outputs["Market Research Agent"],
                        outputs["Campaign Performance Agent"],
                        outputs["Product Strategy Agent"],
                        outputs["Creative Researcher Agent"],
                        routed_context=scoped_contexts.get("Insight Synthesizer Agent", routed_context),
                        domain_context=domain_context,
                        agent_citations=scoped_citation_ids.get("Insight Synthesizer Agent"),
                        abstention_status=abstention_status_str,
                    )
                except Exception as exc:
                    logger.warning("Insight Synthesizer Agent failed: %s", exc)
                    insight_result = LLMResponse(
                        content=get_insight_synthesizer_fallback(metrics),
                        provider="fallback",
                        model="exception-fallback",
                        latency_ms=0,
                        used_mock=True,
                        error=str(exc),
                    )
                outputs["Insight Synthesizer Agent"] = insight_result.content
                if isinstance(insight_result.structured_data, dict):
                    structured_outputs["Insight Synthesizer Agent"] = insight_result.structured_data
                i_status = "failed" if insight_result.error and insight_result.model == "exception-fallback" else "completed"
                self._set_agent_status(
                    "Insight Synthesizer Agent",
                    i_status,
                    summary=insight_result.content[:180],
                    provider=insight_result.provider,
                    model=insight_result.model,
                    latency_ms=insight_result.latency_ms,
                    error=insight_result.error,
                    structured_data=insight_result.structured_data,
                    prompt_version=insight_result.prompt_version,
                    attempts=insight_result.attempts,
                    error_type=insight_result.error_type,
                )
                self._log_agent(run_id, "Insight Synthesizer Agent", i_status, outputs["Insight Synthesizer Agent"])
                self._log_reasoning(run_id, "Insight Synthesizer Agent", insight_result.reasoning_content)

            # Post-Generation Structured Claim Verification (when RAG v2 is active)
            if self.retrieval_gateway.is_rag_v2_enabled():
                primary_structured = (
                    structured_outputs.get("Insight Synthesizer Agent")
                    or structured_outputs.get("Data Analyst Agent")
                    or {}
                )
                post_claims = list(
                    primary_structured.get("strategic_conclusions")
                    or primary_structured.get("verified_observations")
                    or []
                )
                if post_claims and (route_evidence.route == "vector" or run_citations):
                    claim_bundle = self.retrieval_gateway.verify_agent_claims(active_query, post_claims[:6])
                    self.state.route_trace["claim_verification"] = {
                        "claims_checked": len(post_claims[:6]),
                        "verified_citations": len(claim_bundle.citations),
                        "abstention_status": (claim_bundle.abstention or {}).get("status"),
                    }

            outputs = {name: clean_display_text(content) for name, content in outputs.items()}
            recommendations = [] if sales_scope is not None else self.agents.build_recommendations(metrics)
            insights = [v for v in [outputs.get("Data Analyst Agent", ""), outputs.get("Market Research Agent", ""), outputs.get("Campaign Performance Agent", ""), outputs.get("Product Strategy Agent", ""), outputs.get("Creative Researcher Agent", ""), outputs.get("Insight Synthesizer Agent", "")] if v]

            artifact_payload: ArtifactPayload | None = None
            if artifact_type == "chart":
                artifact_payload = build_chart_artifact(
                    run_id=run_id, metrics=metrics, recommendations=recommendations, insights=insights,
                    agent_status=self.state.agent_status, pipeline_status=self.state.status, started_at=self.state.started_at,
                    completed_at=self.state.completed_at, report_path=self.state.report_path, route_trace=self.state.route_trace
                )
                self._log_agent(run_id, "Artifact Composer Agent", "completed", "On-demand chart artifact generated.")
            elif artifact_type == "document":
                self._set_agent_status("Artifact Composer Agent", "running")
                artifact_payload = build_document_artifact(
                    run_id=run_id, user_query=active_query, route_trace=self.state.route_trace, outputs=outputs,
                    model_router=self.router, set_agent_status_fn=self._set_agent_status, log_agent_fn=self._log_agent,
                    log_reasoning_fn=self._log_reasoning, prompt_registry=self.prompt_registry,
                    language_instruction=self.agents.output_language_instruction(),
                )

            temporal_abstention = (
                self._detect_out_of_range_temporal_query(active_query, snapshot)
                if route_evidence.route in {"sql", "hybrid"}
                else None
            )
            if temporal_abstention is not None:
                run_abstention = temporal_abstention
                abstention_status_str = temporal_abstention["status"]
            elif sales_scope is not None and not scope_rows:
                run_abstention = {
                    "status": "INSUFFICIENT_EVIDENCE",
                    "can_answer": False,
                    "reason_codes": ["SQL_SCOPE_NO_ROWS"],
                    "missing_information": [f"Không có dòng bán hàng trong phạm vi {sales_scope.describe()}."],
                }

            pure_vector_abstained = (
                route_evidence.route == "vector"
                and isinstance(run_abstention, dict)
                and run_abstention.get("can_answer") is False
            )
            if temporal_abstention is not None:
                reason_txt = "; ".join(temporal_abstention.get("missing_information") or [])
                next_act = temporal_abstention.get("recommended_next_action") or ""
                response_markdown = (
                    f"## Không đủ dữ liệu thời gian ({temporal_abstention['status']})\n\n"
                    f"- {reason_txt}\n"
                    f"- Khuyến nghị: {next_act}"
                )
            elif sales_scope is not None:
                response_markdown = (
                    route_evidence.sql_evidence
                    if scope_rows else f"Không có dữ liệu bán hàng trong phạm vi **{sales_scope.describe()}**."
                )
            elif pure_vector_abstained:
                reason_txt = "; ".join(run_abstention.get("missing_information") or []) or str(
                    run_abstention.get("recommended_next_action") or "Insufficient verified evidence."
                )
                response_markdown = (
                    f"## Abstention ({run_abstention.get('status', 'INSUFFICIENT_EVIDENCE')})\n\n"
                    f"- Không đủ bằng chứng tri thức đã xác thực để trả lời truy vấn này.\n"
                    f"- Chi tiết: {reason_txt}"
                )
            else:
                response_markdown = format_chat_response(
                    route_trace=self.state.route_trace, outputs=outputs, artifact_type=artifact_type,
                    language=self.settings["pipeline"].get("default_language"),
                )
                q_lower = active_query.lower()
                if ("asp" in q_lower or "aov" in q_lower) and (
                    "order_id" not in response_markdown.lower() or "unsupported" not in response_markdown.lower()
                ):
                    asp_val = metrics.get("ASP")
                    asp_fmt = f"{asp_val:,.0f} VND" if isinstance(asp_val, (int, float)) else "N/A"
                    metric_block = (
                        "\n\n### Kết quả chỉ số xác thực (SQLite)\n"
                        f"- **ASP (Giá bán trung bình - SUPPORTED):** `{asp_fmt}` (`revenue / units_sold`).\n"
                        "- **AOV (Giá trị đơn hàng trung bình - UNSUPPORTED):** **Không khả dụng (`N/A`)** vì bảng `sales` hiện thiếu cột `order_id` (mỗi dòng là lô bán nhiều đơn vị)."
                    )
                    response_markdown = f"{response_markdown}{metric_block}"
            signals_written = self._ensure_signal_updates(response_markdown, run_id)
            duration_seconds = time.perf_counter() - started
            completed_at = datetime.utcnow()
            report_res = self.tool_registry.execute(
                "export_report",
                {
                    "run_id": run_id,
                    "metrics": metrics,
                    "agent_outputs": outputs,
                    "search_results": search_results,
                    "recommendations": recommendations,
                    "structured_outputs": structured_outputs,
                    "citations": run_citations,
                    "abstention": run_abstention,
                },
            )
            if report_res.ok and isinstance(report_res.data, str):
                report_markdown = report_res.data
            else:
                report_markdown = self.report_exporter.sanitize_report_markdown(
                    self.report_exporter.build_report(
                        run_id=run_id,
                        metrics=metrics,
                        agent_outputs=outputs,
                        search_results=search_results,
                        recommendations=recommendations,
                        structured_outputs=structured_outputs,
                        citations=run_citations,
                        abstention=run_abstention,
                    )
                )
            agent_logs_payload = [entry.model_dump(mode="json") for entry in self.agent_logs if entry.run_id == run_id]
            self.state.route_trace["tool_executions"] = self.tool_registry.execution_log[tool_log_start:]
            self.state.abstention = run_abstention

            dashboard_payload = build_dashboard(
                run_id=run_id, metrics=metrics, agent_status=self.state.agent_status, insights=insights,
                recommendations=recommendations, pipeline_status="COMPLETED", started_at=self.state.started_at,
                completed_at=completed_at, report_path=self.state.report_path, route_trace=self.state.route_trace,
                citations=run_citations, abstention=run_abstention, retrieval_trace=run_retrieval_trace,
            )
            saved_paths = self.repository.save_run_artifacts(
                run_id=run_id, dashboard_data=dashboard_payload.model_dump(mode="json"), report_markdown=report_markdown,
                agent_logs=agent_logs_payload, response_markdown=response_markdown,
                artifact_payload=artifact_payload.model_dump(mode="json") if artifact_payload else None
            )
            log_run(
                run_id=run_id, market_topic=market_topic, report_filename=Path(saved_paths["report_path"]).name,
                report_length=len(report_markdown), qa_passed=True, signals_written=signals_written, duration_seconds=duration_seconds,
                user_query=active_query,
                db_path=self.memory_db_path,
            )
            try:
                knowledge_ids = list(
                    dict.fromkeys(
                        str(c.get("source_id") or c.get("citation_id") or "")
                        for c in (run_citations or [])
                        if c.get("source_id") or c.get("citation_id")
                    )
                )
                est_tokens = estimate_tokens(active_query) + estimate_tokens(response_markdown or "") + estimate_tokens(report_markdown or "")
                self.trace_logger.emit(
                    PipelineTraceRecord(
                        request_id=request_id,
                        run_id=run_id,
                        status="COMPLETED",
                        user_query=active_query,
                        route=(self.state.route_trace or {}).get("route"),
                        analysis_mode=analysis_mode,
                        data_source=data_source,
                        agent_execution_trace=[
                            {
                                "name": a.name,
                                "status": a.status,
                                "latency_ms": a.latency_ms,
                                "provider": a.provider,
                                "model": a.model,
                                "error_type": a.error_type,
                            }
                            for a in self.state.agent_status
                        ],
                        tool_execution_trace=list((self.state.route_trace or {}).get("tool_executions") or []),
                        retrieval_trace=run_retrieval_trace,
                        knowledge_ids_used=knowledge_ids,
                        latency_ms=int(round(duration_seconds * 1000)),
                        usage_metrics={"estimated_total": est_tokens},
                        cost_estimate_usd=0.0,
                    )
                )
            except Exception as trace_exc:
                logger.warning("Failed to emit JSONL trace for run %s: %s", run_id, trace_exc)

            with self.lock:
                self.state.completed_at = completed_at
                self.state.error = None
                self.state.response_markdown = response_markdown
                self.state.artifact = artifact_payload
                self.state.report_path = saved_paths["report_path"]
                self.state.dashboard_path = saved_paths["dashboard_path"]
                self.state.status = "COMPLETED"
                self.state_manager.save_state()

            return {
                "run_id": run_id,
                "response_markdown": response_markdown,
                "report_markdown": report_markdown,
                "artifact": artifact_payload.model_dump(mode="json") if artifact_payload else None,
                "status": "COMPLETED",
            }
        except Exception as exc:
            self.state.status = "FAILED"
            self.state.completed_at = datetime.utcnow()
            self.state.error = str(exc)
            for agent in self.state.agent_status:
                if agent.status == "running":
                    agent.status = "failed"
                    agent.error = str(exc)
            self.state_manager.save_state()
            self._log_agent(self.state.run_id or run_id or "unknown", "Pipeline", "failed", str(exc))
            log_run(
                run_id=self.state.run_id or run_id or "unknown", market_topic=self.settings["pipeline"]["market_topic"],
                error_message=str(exc), duration_seconds=time.perf_counter() - started,
                db_path=self.memory_db_path,
            )
            try:
                self.trace_logger.emit(
                    PipelineTraceRecord(
                        request_id=request_id,
                        run_id=self.state.run_id or run_id or "unknown",
                        status="FAILED",
                        user_query=user_query or "",
                        analysis_mode=analysis_mode,
                        data_source=data_source,
                        error_classification=type(exc).__name__,
                        latency_ms=int(round((time.perf_counter() - started) * 1000)),
                    )
                )
            except Exception:
                pass
            raise
