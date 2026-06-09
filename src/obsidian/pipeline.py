from __future__ import annotations

import json
import os
import threading
import time
import uuid
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import PROCESSED_DATA_DIR, load_pipeline_settings, setup_logging
from src.memory import count_signals_for_run, log_run, write_signal
from src.obsidian.agents import ObsidianAgents
from src.obsidian.llm import LLMResponse, ModelRouterTool
from src.obsidian.metrics import MetricsTool
from src.obsidian.router_agent import MarketingRouterAgent
from src.obsidian.reporting import ReportExportTool, format_currency
from src.obsidian.repository import DatabaseTool
from src.obsidian.schemas import AgentLogEntry, AgentStatus, DashboardData, KPIValue, PipelineState
from src.obsidian.search import DDGSSearchTool
from src.runtime_data import build_signal_fallback_entries
from src.tools import EnterpriseDataTools


logger = setup_logging("obsidian_pipeline")
ENABLE_LLM_REPORT_WRITER = os.getenv("ENABLE_LLM_REPORT_WRITER", "false").lower() in {"1", "true", "yes", "on"}


class ObsidianPipelineService:
    def __init__(self, repository: DatabaseTool | None = None) -> None:
        self.repository = repository or DatabaseTool()
        self.metrics_tool = MetricsTool()
        self.router = ModelRouterTool()
        self.router_agent = MarketingRouterAgent(
            model_router=self.router,
            data_tools=EnterpriseDataTools(db_path=str(self.repository.db_path)),
        )
        self.search_tool = DDGSSearchTool()
        self.agents = ObsidianAgents(self.router)
        self.report_exporter = ReportExportTool()
        self.settings = load_pipeline_settings()
        self.state = PipelineState()
        self.agent_logs: list[AgentLogEntry] = []
        self.lock = threading.Lock()
        self.state_file = PROCESSED_DATA_DIR / "obsidian_pipeline_state.json"
        self._restore_state()

    def _path_in_processed_dir(self, path_value: str | None) -> bool:
        if not path_value:
            return False
        try:
            return Path(path_value).resolve().is_relative_to(self.repository.processed_dir.resolve())
        except Exception:
            return False

    def _load_dashboard_payload(self, run_id: str) -> dict[str, Any] | None:
        dashboard_path = self.repository.runs_dir / f"{run_id}_dashboard.json"
        if not dashboard_path.exists():
            return None
        with suppress(OSError, json.JSONDecodeError):
            return json.loads(dashboard_path.read_text(encoding="utf-8"))
        return None

    def _restore_latest_persisted_run(self) -> bool:
        latest_runs = self.repository.list_runs(limit=1)
        if not latest_runs:
            return False
        latest = latest_runs[0]
        dashboard_payload = self._load_dashboard_payload(latest["run_id"])
        if not dashboard_payload:
            return False

        last_run = dashboard_payload.get("last_run", {})
        started_at = last_run.get("started_at")
        completed_at = last_run.get("completed_at")
        self.state = PipelineState(
            run_id=latest["run_id"],
            status=str(latest.get("status", "COMPLETED")).upper(),
            started_at=datetime.fromisoformat(started_at) if started_at else None,
            completed_at=datetime.fromisoformat(completed_at) if completed_at else None,
            report_path=latest.get("report_path"),
            dashboard_path=str(self.repository.runs_dir / f"{latest['run_id']}_dashboard.json"),
            error=None,
            agent_status=[AgentStatus.model_validate(item) for item in dashboard_payload.get("agent_status", [])],
            route_trace=dashboard_payload.get("route_trace", {}),
        )
        self._save_state()
        return True

    def _ensure_persisted_state(self) -> None:
        if self.state.status == "RUNNING":
            return
        if self.state.run_id and self._path_in_processed_dir(self.state.dashboard_path) and Path(self.state.dashboard_path).exists():
            return
        self._restore_latest_persisted_run()

    def _restore_state(self) -> None:
        if not self.state_file.exists():
            self._restore_latest_persisted_run()
            return
        try:
            restored = PipelineState.model_validate_json(self.state_file.read_text(encoding="utf-8"))
            if restored.status == "RUNNING":
                restored.status = "FAILED"
                restored.completed_at = datetime.utcnow()
                restored.error = "Pipeline state was restored after process restart during an active run."
                for agent in restored.agent_status:
                    if agent.status == "running":
                        agent.status = "failed"
                        agent.error = restored.error
            self.state = restored
            self._ensure_persisted_state()
            if self.state.run_id:
                self.agent_logs = [
                    AgentLogEntry.model_validate(item)
                    for item in self.get_agent_logs(run_id=self.state.run_id)
                ]
        except Exception as exc:
            logger.warning("Failed to restore pipeline state from %s: %s", self.state_file, exc)
            self._restore_latest_persisted_run()

    def _save_state(self) -> None:
        self.state_file.write_text(
            self.state.model_dump_json(indent=2),
            encoding="utf-8",
        )

    def _log_agent(self, run_id: str, agent_name: str, status: str, message: str) -> None:
        entry = AgentLogEntry(
            run_id=run_id,
            agent_name=agent_name,
            status=status,
            message=message,
        )
        self.agent_logs.append(entry)
        logger.info("[%s] %s: %s", agent_name, status, message)

    def _set_agent_status(self, name: str, status: str, **kwargs: Any) -> None:
        existing = next((item for item in self.state.agent_status if item.name == name), None)
        if existing is None:
            agent = AgentStatus(name=name, status=status, **kwargs)
            self.state.agent_status.append(agent)
        else:
            existing.status = status
            for key, value in kwargs.items():
                setattr(existing, key, value)
            existing.updated_at = datetime.utcnow()
        self._save_state()

    def get_status(self) -> PipelineState:
        self._ensure_persisted_state()
        return self.state

    def get_agent_logs(self, run_id: str | None = None) -> list[dict[str, Any]]:
        records = self.agent_logs
        if run_id:
            records = [item for item in records if item.run_id == run_id]
        if records:
            return [item.model_dump(mode="json") for item in records]

        target_run = run_id or self.state.run_id
        if not target_run:
            return []
        logs_path = self.repository.runs_dir / f"{target_run}_agent_logs.json"
        if not logs_path.exists():
            return []
        with suppress(OSError, json.JSONDecodeError):
            return json.loads(logs_path.read_text(encoding="utf-8"))
        return []

    def _build_kpi_cards(self, metrics: dict[str, Any]) -> list[KPIValue]:
        missing = metrics["unavailable_metrics"]
        return [
            KPIValue(
                key="revenue",
                label="Doanh thu",
                value=metrics["revenue"],
                display_value=format_currency(metrics["revenue"]),
                unit="VND",
                description="Tổng doanh thu từ dữ liệu bán hàng.",
            ),
            KPIValue(
                key="units_sold",
                label="Số lượng bán",
                value=metrics["units_sold"],
                display_value=f"{metrics['units_sold']:,}",
                description="Tổng số sản phẩm đã bán trong tập dữ liệu.",
            ),
            KPIValue(
                key="profit",
                label="Lợi nhuận",
                value=metrics["profit"],
                display_value=format_currency(metrics["profit"]),
                unit="VND",
                description="Doanh thu trừ tổng chi tiêu marketing.",
            ),
            KPIValue(
                key="conversion_rate",
                label="Tỷ lệ chuyển đổi",
                value=metrics["conversion_rate"],
                display_value=f"{(metrics['conversion_rate'] or 0):.2%}",
                description="Số chuyển đổi chia cho độ phủ chiến dịch.",
            ),
            KPIValue(
                key="roas",
                label="ROAS",
                value=metrics["ROAS"],
                display_value=f"{(metrics['ROAS'] or 0):.2f}x",
                description="Doanh thu chia cho tổng chi phí chiến dịch.",
            ),
            KPIValue(
                key="roi",
                label="ROI",
                value=metrics["ROI"],
                display_value=f"{(metrics['ROI'] or 0):.2f}x",
                description="Lợi nhuận chia cho tổng chi phí chiến dịch.",
            ),
            KPIValue(
                key="ctr",
                label="CTR",
                value=None,
                display_value="Thiếu dữ liệu",
                status="missing",
                description=missing["CTR"],
            ),
            KPIValue(
                key="cpc",
                label="CPC",
                value=None,
                display_value="Thiếu dữ liệu",
                status="missing",
                description=missing["CPC"],
            ),
        ]

    def _build_dashboard(self, run_id: str, metrics: dict[str, Any], agent_status: list[AgentStatus], insights: list[str], recommendations: list[Any]) -> DashboardData:
        product_labels = list(metrics["product_units"].keys())[:8]
        product_units = [metrics["product_units"][label] for label in product_labels]
        campaign_labels = [row["campaign_name"] for row in metrics["campaign_success_score"]["top_campaigns"]]
        campaign_scores = [row["campaign_success_score"] for row in metrics["campaign_success_score"]["top_campaigns"]]
        revenue_by_campaign_labels = [row["campaign_name"] for row in metrics["campaign_sales"][:8]]
        revenue_by_campaign_values = [round(row["revenue"], 2) for row in metrics["campaign_sales"][:8]]
        sales_trend_labels = list(metrics["monthly_revenue"].keys())
        sales_trend_values = list(metrics["monthly_revenue"].values())

        charts = {
            "revenue_by_campaign": {
                "chart_type": "bar",
                "title": "Doanh thu theo chiến dịch",
                "labels": revenue_by_campaign_labels,
                "datasets": [{"label": "Doanh thu", "data": revenue_by_campaign_values, "backgroundColor": "#5b7cfa"}],
                "meta": {},
            },
            "product_sales_ranking": {
                "chart_type": "bar",
                "title": "Xếp hạng doanh số sản phẩm",
                "labels": product_labels,
                "datasets": [{"label": "Số lượng bán", "data": product_units, "backgroundColor": "#8b5cf6"}],
                "meta": {},
            },
            "campaign_roi": {
                "chart_type": "bar",
                "title": "Điểm hiệu quả chiến dịch",
                "labels": campaign_labels,
                "datasets": [{"label": "Điểm hiệu quả", "data": campaign_scores, "backgroundColor": "#3b82f6"}],
                "meta": {},
            },
            "sales_trend": {
                "chart_type": "line",
                "title": "Xu hướng doanh thu",
                "labels": sales_trend_labels,
                "datasets": [{"label": "Doanh thu", "data": sales_trend_values, "borderColor": "#60a5fa", "backgroundColor": "rgba(96,165,250,0.15)"}],
                "meta": {},
            },
            "conversion_funnel": {
                "chart_type": "funnel",
                "title": "Phễu chuyển đổi",
                "labels": ["Độ phủ", "Chuyển đổi", "Số lượng bán"],
                "datasets": [{"label": "Phễu xử lý", "data": [metrics["transactions"] * 50, metrics["CPA/CAC"] and round(metrics["total_marketing_spend"] / metrics["CPA/CAC"]) or 0, metrics["units_sold"]], "backgroundColor": ["#4f46e5", "#6366f1", "#8b5cf6"]}],
                "meta": {},
            },
            "product_matrix": {
                "chart_type": "scatter",
                "title": "Ma trận sản phẩm",
                "labels": product_labels,
                "datasets": [
                    {
                        "label": "Sản phẩm",
                        "data": [{"x": metrics["product_units"][label], "y": round(metrics["product_revenue"][label], 2), "label": label} for label in product_labels],
                        "backgroundColor": "#38bdf8",
                    }
                ],
                "meta": {},
            },
            "channel_performance": {
                "chart_type": "radar",
                "title": "Hiệu quả kênh",
                "labels": [row["channel"] for row in metrics["campaign_success_score"]["top_campaigns"]],
                "datasets": [
                    {"label": "ROI", "data": [row["roi"] for row in metrics["campaign_success_score"]["top_campaigns"]], "borderColor": "#818cf8"},
                    {"label": "Chuyển đổi", "data": [row["conversions"] for row in metrics["campaign_success_score"]["top_campaigns"]], "borderColor": "#c084fc"},
                ],
                "meta": {},
            },
        }

        return DashboardData(
            kpi_cards=self._build_kpi_cards(metrics),
            charts=charts,
            agent_status=agent_status,
            insights=insights,
            recommendations=recommendations,
            last_run={
                "run_id": run_id,
                "status": self.state.status,
                "started_at": self.state.started_at.isoformat() if self.state.started_at else None,
                "completed_at": self.state.completed_at.isoformat() if self.state.completed_at else None,
                "report_path": self.state.report_path,
            },
            route_trace=self.state.route_trace,
        )

    def _ensure_signal_updates(self, report_content: str, run_id: str) -> int:
        recent_count = count_signals_for_run(
            run_id=run_id,
            minutes=self.settings["pipeline"]["signal_recent_window_minutes"],
        )
        if recent_count >= 3:
            return recent_count

        success_count = 0
        for entry in build_signal_fallback_entries(report_content, db_path=self.repository.db_path):
            result = write_signal(
                insight_type=entry["insight_type"],
                learning_content=entry["learning_content"],
                run_id=run_id,
            )
            if "✅" in result:
                success_count += 1
        return success_count

    def run_pipeline_async(self, user_query: str | None = None) -> dict[str, str]:
        with self.lock:
            if self.state.status == "RUNNING":
                raise RuntimeError("Pipeline is already running.")
            run_id = uuid.uuid4().hex[:8]
            thread = threading.Thread(target=self.run_pipeline_sync, args=(run_id, user_query), daemon=True)
            thread.start()
            return {"run_id": run_id, "status": "queued"}

    def run_pipeline_sync(self, run_id: str | None = None, user_query: str | None = None) -> dict[str, Any]:
        with self.lock:
            run_id = run_id or uuid.uuid4().hex[:8]
            self.agent_logs = [entry for entry in self.agent_logs if entry.run_id != run_id]
            self.state = PipelineState(
                run_id=run_id,
                status="RUNNING",
                started_at=datetime.utcnow(),
                agent_status=[AgentStatus(name=name, status="pending") for name in self.agents.AGENT_SEQUENCE],
                route_trace={},
            )
            self._save_state()

        started = time.perf_counter()
        try:
            snapshot = self.repository.load_snapshot()
            metrics = self.metrics_tool.compute(snapshot)
            market_topic = self.settings["pipeline"]["market_topic"]
            active_query = user_query or market_topic
            route_evidence = self.router_agent.gather_evidence(active_query)
            routed_context = route_evidence.render_for_agents()
            self.state.route_trace = {
                "route": route_evidence.route,
                "user_query": route_evidence.user_query,
                "sql_query": route_evidence.sql_query,
                "sql_evidence": route_evidence.sql_evidence,
                "vector_evidence": route_evidence.vector_evidence,
            }
            self._save_state()
            search_results = self.search_tool.search(f"{active_query} technology trends and smartphone market")

            outputs: dict[str, str] = {}
            outputs["Router Agent"] = routed_context
            self._log_agent(run_id, "Router Agent", "completed", routed_context)

            self._set_agent_status("Data Analyst Agent", "running")
            data_result = self.agents.run_data_analyst(metrics, routed_context=routed_context)
            outputs["Data Analyst Agent"] = data_result.content
            self._set_agent_status("Data Analyst Agent", "completed", summary=data_result.content[:180], provider=data_result.provider, model=data_result.model, latency_ms=data_result.latency_ms, error=data_result.error)
            self._log_agent(run_id, "Data Analyst Agent", "completed", outputs["Data Analyst Agent"])

            self._set_agent_status("Market Research Agent", "running")
            research_result = self.agents.run_market_research(active_query, search_results, routed_context=routed_context)
            outputs["Market Research Agent"] = research_result.content
            self._set_agent_status("Market Research Agent", "completed", summary=research_result.content[:180], provider=research_result.provider, model=research_result.model, latency_ms=research_result.latency_ms, error=research_result.error)
            self._log_agent(run_id, "Market Research Agent", "completed", outputs["Market Research Agent"])

            self._set_agent_status("Campaign Performance Agent", "running")
            campaign_result = self.agents.run_campaign_performance(metrics, routed_context=routed_context)
            outputs["Campaign Performance Agent"] = campaign_result.content
            self._set_agent_status("Campaign Performance Agent", "completed", summary=campaign_result.content[:180], provider=campaign_result.provider, model=campaign_result.model, latency_ms=campaign_result.latency_ms, error=campaign_result.error)
            self._log_agent(run_id, "Campaign Performance Agent", "completed", outputs["Campaign Performance Agent"])

            self._set_agent_status("Product Strategy Agent", "running")
            product_result = self.agents.run_product_strategy(metrics, routed_context=routed_context)
            outputs["Product Strategy Agent"] = product_result.content
            self._set_agent_status("Product Strategy Agent", "completed", summary=product_result.content[:180], provider=product_result.provider, model=product_result.model, latency_ms=product_result.latency_ms, error=product_result.error)
            self._log_agent(run_id, "Product Strategy Agent", "completed", outputs["Product Strategy Agent"])

            self._set_agent_status("Insight Synthesizer Agent", "running")
            insight_result = self.agents.run_insight_synthesizer(
                metrics,
                outputs["Data Analyst Agent"],
                outputs["Market Research Agent"],
                outputs["Campaign Performance Agent"],
                outputs["Product Strategy Agent"],
                routed_context=routed_context,
            )
            outputs["Insight Synthesizer Agent"] = insight_result.content
            self._set_agent_status("Insight Synthesizer Agent", "completed", summary=insight_result.content[:180], provider=insight_result.provider, model=insight_result.model, latency_ms=insight_result.latency_ms, error=insight_result.error)
            self._log_agent(run_id, "Insight Synthesizer Agent", "completed", outputs["Insight Synthesizer Agent"])

            recommendations = self.agents.build_recommendations(metrics)

            self._set_agent_status("Report Writer Agent", "running")
            if ENABLE_LLM_REPORT_WRITER:
                report_result = self.router.complete(
                    agent_name="Report Writer Agent",
                    system_prompt=(
                        "Bạn là một Chuyên gia phân tích dữ liệu Marketing cao cấp. "
                        "Bạn chỉ được phép viết báo cáo hoàn toàn bằng tiếng Việt, dùng thuật ngữ marketing chuyên nghiệp, "
                        "giữ nguyên cấu trúc tiêu đề đã cung cấp và tuyệt đối không bịa chỉ số khi dữ liệu không đủ."
                    ),
                    user_prompt=(
                        f"Metrics: {metrics}\n"
                        f"Data Analyst: {outputs['Data Analyst Agent']}\n"
                        f"Market Research: {outputs['Market Research Agent']}\n"
                        f"Campaign Performance: {outputs['Campaign Performance Agent']}\n"
                        f"Product Strategy: {outputs['Product Strategy Agent']}\n"
                        f"Insight Synthesis: {outputs['Insight Synthesizer Agent']}\n"
                        f"Ngữ cảnh evidence đã truy xuất: {routed_context}\n"
                        f"Recommendations: {[item.model_dump() for item in recommendations]}\n"
                        "Hãy viết Báo cáo Obsidian Marketing Intelligence với đúng 11 đề mục đã cung cấp, hoàn toàn bằng tiếng Việt."
                    ),
                    fallback_builder=lambda: self.report_exporter.build_report(run_id, metrics, outputs, search_results, recommendations),
                )
                report_markdown = report_result.content
            else:
                report_markdown = self.report_exporter.build_report(run_id, metrics, outputs, search_results, recommendations)
                report_result = LLMResponse(
                    content="Đã tạo báo cáo theo chế độ tất định.",
                    provider="deterministic",
                    model="report-exporter",
                    latency_ms=0,
                    used_mock=True,
                    error="Đã tắt chế độ viết báo cáo bằng LLM để ưu tiên đầu ra tất định.",
                )

            if not self.report_exporter.report_meets_contract(report_markdown):
                report_markdown = self.report_exporter.build_report(run_id, metrics, outputs, search_results, recommendations)
                if report_result.provider not in {"deterministic", "fallback"}:
                    report_result.error = "LLM report replaced because the output failed report contract validation."
            outputs["Report Writer Agent"] = report_markdown
            self._set_agent_status("Report Writer Agent", "completed", summary="Report generated.", provider=report_result.provider, model=report_result.model, latency_ms=report_result.latency_ms, error=report_result.error)
            self._log_agent(run_id, "Report Writer Agent", "completed", "Structured report generated.")

            report_filename_timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            report_path = self.repository.processed_dir / f"Obsidian_Intelligence_Report_{run_id}_{report_filename_timestamp}.md"
            dashboard_path = self.repository.runs_dir / f"{run_id}_dashboard.json"
            logs_path = self.repository.runs_dir / f"{run_id}_agent_logs.json"
            signals_written = self._ensure_signal_updates(report_markdown, run_id)
            duration_seconds = time.perf_counter() - started

            self.state.status = "COMPLETED"
            self.state.completed_at = datetime.utcnow()
            self.state.report_path = str(report_path)
            self.state.dashboard_path = str(dashboard_path)
            self.state.error = None
            self._save_state()

            dashboard = self._build_dashboard(
                run_id=run_id,
                metrics=metrics,
                agent_status=self.state.agent_status,
                insights=[
                    outputs["Data Analyst Agent"],
                    outputs["Market Research Agent"],
                    outputs["Campaign Performance Agent"],
                    outputs["Product Strategy Agent"],
                    outputs["Insight Synthesizer Agent"],
                ],
                recommendations=recommendations,
            )

            report_path.write_text(report_markdown, encoding="utf-8")
            dashboard_path.write_text(
                json.dumps(dashboard.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logs_path.write_text(
                json.dumps(
                    [entry.model_dump(mode="json") for entry in self.agent_logs if entry.run_id == run_id],
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )

            log_run(
                run_id=run_id,
                market_topic=market_topic,
                report_filename=report_path.name,
                report_length=len(report_markdown),
                qa_passed=True,
                signals_written=signals_written,
                duration_seconds=duration_seconds,
            )

            return {
                "run_id": run_id,
                "report_path": str(report_path),
                "dashboard_path": str(dashboard_path),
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
            self._save_state()
            self._log_agent(self.state.run_id or run_id or "unknown", "Pipeline", "failed", str(exc))
            log_run(
                run_id=self.state.run_id or run_id or "unknown",
                market_topic=self.settings["pipeline"]["market_topic"],
                error_message=str(exc),
                duration_seconds=time.perf_counter() - started,
            )
            raise

    def get_dashboard_data(self, run_id: str | None = None) -> dict[str, Any]:
        self._ensure_persisted_state()
        target_run = run_id or self.state.run_id
        if not target_run:
            latest_runs = self.repository.list_runs(limit=1)
            if latest_runs:
                target_run = latest_runs[0]["run_id"]
            else:
                return DashboardData(
                    kpi_cards=[],
                    charts={},
                    agent_status=[],
                    insights=[],
                    recommendations=[],
                    last_run={},
                    route_trace={},
                ).model_dump(mode="json")

        dashboard_path = self.repository.runs_dir / f"{target_run}_dashboard.json"
        if not dashboard_path.exists():
            latest_runs = self.repository.list_runs(limit=1)
            if latest_runs and latest_runs[0]["run_id"] != target_run:
                fallback_payload = self._load_dashboard_payload(latest_runs[0]["run_id"])
                if fallback_payload:
                    return fallback_payload
            return DashboardData(
                kpi_cards=[],
                charts={},
                agent_status=self.state.agent_status,
                insights=[],
                recommendations=[],
                last_run={"run_id": target_run, "status": self.state.status},
                route_trace=self.state.route_trace,
            ).model_dump(mode="json")
        return json.loads(dashboard_path.read_text(encoding="utf-8"))

    def get_run_history(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.repository.list_runs(limit=limit)
