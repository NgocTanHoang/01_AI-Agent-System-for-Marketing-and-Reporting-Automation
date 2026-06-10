from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import load_pipeline_settings, setup_logging
from src.memory import count_signals_for_run, log_run, write_signal
from src.core.agents import MarketingAgents
from src.core.metrics import MetricsTool
from src.core.router_agent import MarketingRouterAgent
from src.core.reporting import ReportExportTool, format_currency
from src.core.repository import DatabaseTool
from src.core.schemas import AgentLogEntry, AgentStatus, ArtifactPayload, DashboardData, KPIValue, PipelineState
from src.core.search import DDGSSearchTool
from src.core.llm import ModelRouterTool
from src.runtime_data import build_signal_fallback_entries
from src.tools import EnterpriseDataTools


logger = setup_logging("core_pipeline")


class CorePipelineService:
    def __init__(self, repository: DatabaseTool | None = None) -> None:
        self.repository = repository or DatabaseTool()
        self.metrics_tool = MetricsTool()
        self.router = ModelRouterTool()
        self.router_agent = MarketingRouterAgent(
            model_router=self.router,
            data_tools=EnterpriseDataTools(db_path=str(self.repository.db_path)),
        )
        self.search_tool = DDGSSearchTool()
        self.agents = MarketingAgents(self.router)
        self.report_exporter = ReportExportTool()
        self.settings = load_pipeline_settings()
        self.state = PipelineState()
        self.agent_logs: list[AgentLogEntry] = []
        self.lock = threading.Lock()
        self.state_file = self.repository.processed_dir / "pipeline_state.json"
        self.legacy_state_files = [
            self.repository.processed_dir / "core_pipeline_state.json",
            self.repository.processed_dir / "obsidian_pipeline_state.json",
        ]
        self._restore_state()

    def _path_in_processed_dir(self, path_value: str | None) -> bool:
        if not path_value:
            return False
        try:
            return Path(path_value).resolve().is_relative_to(self.repository.processed_dir.resolve())
        except Exception:
            return False

    def _load_dashboard_payload(self, run_id: str) -> dict[str, Any] | None:
        return self.repository.load_dashboard_artifact(run_id)

    def _latest_persisted_run(self) -> dict[str, Any] | None:
        runs = self.repository.list_runs(limit=20)
        if not runs:
            return None
        for run in runs:
            if run.get("status", "").upper() == "COMPLETED":
                return run
        return runs[0]

    def _restore_latest_persisted_run(self) -> bool:
        latest = self._latest_persisted_run()
        if not latest:
            return False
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
            response_markdown=dashboard_payload.get("response_markdown"),
            artifact=ArtifactPayload.model_validate(dashboard_payload["artifact"]) if dashboard_payload.get("artifact") else None,
        )
        self._save_state()
        return True

    def _ensure_persisted_state(self) -> None:
        if self.state.status in {"RUNNING", "FAILED"}:
            return
        if self.state.run_id and self._path_in_processed_dir(self.state.dashboard_path) and Path(self.state.dashboard_path).exists():
            return
        self._restore_latest_persisted_run()

    def _restore_state(self) -> None:
        state_path = self.state_file if self.state_file.exists() else next((path for path in self.legacy_state_files if path.exists()), None)
        if state_path is None:
            self._restore_latest_persisted_run()
            return
        try:
            restored = PipelineState.model_validate_json(state_path.read_text(encoding="utf-8"))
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
        return self.repository.load_agent_logs(target_run)

    def _build_kpi_cards(self, metrics: dict[str, Any]) -> list[KPIValue]:
        missing = metrics["unavailable_metrics"]
        return [
            KPIValue(
                key="revenue",
                label="Doanh thu",
                value=metrics["revenue"],
                display_value=format_currency(metrics["revenue"]),
                unit="VND",
                description="Tá»•ng doanh thu tá»« dá»¯ liá»‡u bÃ¡n hÃ ng.",
            ),
            KPIValue(
                key="units_sold",
                label="Sá»‘ lÆ°á»£ng bÃ¡n",
                value=metrics["units_sold"],
                display_value=f"{metrics['units_sold']:,}",
                description="Tá»•ng sá»‘ sáº£n pháº©m Ä‘Ã£ bÃ¡n trong táº­p dá»¯ liá»‡u.",
            ),
            KPIValue(
                key="profit",
                label="Lá»£i nhuáº­n",
                value=metrics["profit"],
                display_value=format_currency(metrics["profit"]),
                unit="VND",
                description="Doanh thu trá»« tá»•ng chi tiÃªu marketing.",
            ),
            KPIValue(
                key="conversion_rate",
                label="Tá»· lá»‡ chuyá»ƒn Ä‘á»•i",
                value=metrics["conversion_rate"],
                display_value=f"{(metrics['conversion_rate'] or 0):.2%}",
                description="Sá»‘ chuyá»ƒn Ä‘á»•i chia cho Ä‘á»™ phá»§ chiáº¿n dá»‹ch.",
            ),
            KPIValue(
                key="roas",
                label="ROAS",
                value=metrics["ROAS"],
                display_value=f"{(metrics['ROAS'] or 0):.2f}x",
                description="Doanh thu chia cho tá»•ng chi phÃ­ chiáº¿n dá»‹ch.",
            ),
            KPIValue(
                key="roi",
                label="ROI",
                value=metrics["ROI"],
                display_value=f"{(metrics['ROI'] or 0):.2f}x",
                description="Lá»£i nhuáº­n chia cho tá»•ng chi phÃ­ chiáº¿n dá»‹ch.",
            ),
            KPIValue(
                key="ctr",
                label="CTR",
                value=None,
                display_value="Thiáº¿u dá»¯ liá»‡u",
                status="missing",
                description=missing["CTR"],
            ),
            KPIValue(
                key="cpc",
                label="CPC",
                value=None,
                display_value="Thiáº¿u dá»¯ liá»‡u",
                status="missing",
                description=missing["CPC"],
            ),
        ]

    def _build_dashboard(
        self,
        run_id: str,
        metrics: dict[str, Any],
        agent_status: list[AgentStatus],
        insights: list[str],
        recommendations: list[Any],
    ) -> DashboardData:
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
                "title": "Doanh thu theo chiáº¿n dá»‹ch",
                "labels": revenue_by_campaign_labels,
                "datasets": [{"label": "Doanh thu", "data": revenue_by_campaign_values, "backgroundColor": "#5b7cfa"}],
                "meta": {},
            },
            "product_sales_ranking": {
                "chart_type": "bar",
                "title": "Xáº¿p háº¡ng doanh sá»‘ sáº£n pháº©m",
                "labels": product_labels,
                "datasets": [{"label": "Sá»‘ lÆ°á»£ng bÃ¡n", "data": product_units, "backgroundColor": "#8b5cf6"}],
                "meta": {},
            },
            "campaign_roi": {
                "chart_type": "bar",
                "title": "Äiá»ƒm hiá»‡u quáº£ chiáº¿n dá»‹ch",
                "labels": campaign_labels,
                "datasets": [{"label": "Äiá»ƒm hiá»‡u quáº£", "data": campaign_scores, "backgroundColor": "#3b82f6"}],
                "meta": {},
            },
            "sales_trend": {
                "chart_type": "line",
                "title": "Xu hÆ°á»›ng doanh thu",
                "labels": sales_trend_labels,
                "datasets": [{"label": "Doanh thu", "data": sales_trend_values, "borderColor": "#60a5fa", "backgroundColor": "rgba(96,165,250,0.15)"}],
                "meta": {},
            },
            "conversion_funnel": {
                "chart_type": "funnel",
                "title": "Phá»…u chuyá»ƒn Ä‘á»•i",
                "labels": ["Äá»™ phá»§", "Chuyá»ƒn Ä‘á»•i", "Sá»‘ lÆ°á»£ng bÃ¡n"],
                "datasets": [{"label": "Phá»…u xá»­ lÃ½", "data": [metrics["transactions"] * 50, metrics["CPA/CAC"] and round(metrics["total_marketing_spend"] / metrics["CPA/CAC"]) or 0, metrics["units_sold"]], "backgroundColor": ["#4f46e5", "#6366f1", "#8b5cf6"]}],
                "meta": {},
            },
            "product_matrix": {
                "chart_type": "scatter",
                "title": "Ma tráº­n sáº£n pháº©m",
                "labels": product_labels,
                "datasets": [
                    {
                        "label": "Sáº£n pháº©m",
                        "data": [{"x": metrics["product_units"][label], "y": round(metrics["product_revenue"][label], 2), "label": label} for label in product_labels],
                        "backgroundColor": "#38bdf8",
                    }
                ],
                "meta": {},
            },
            "channel_performance": {
                "chart_type": "radar",
                "title": "Hiá»‡u quáº£ kÃªnh",
                "labels": [row["channel"] for row in metrics["campaign_success_score"]["top_campaigns"]],
                "datasets": [
                    {"label": "ROI", "data": [row["roi"] for row in metrics["campaign_success_score"]["top_campaigns"]], "borderColor": "#818cf8"},
                    {"label": "Chuyá»ƒn Ä‘á»•i", "data": [row["conversions"] for row in metrics["campaign_success_score"]["top_campaigns"]], "borderColor": "#c084fc"},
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
            if "âœ“" in result or "Ã¢Å“â€¦" in result:
                success_count += 1
        return success_count

    @staticmethod
    def _normalize_text(value: str | None) -> str:
        return (value or "").strip().lower()

    def _needs_web_search(self, user_query: str, route: str) -> bool:
        normalized = self._normalize_text(user_query)
        market_keywords = (
            "trend",
            "xu hÆ°á»›ng",
            "xu huong",
            "thá»‹ trÆ°á»ng",
            "thi truong",
            "insight",
            "Ä‘á»‘i thá»§",
            "doi thu",
            "cáº¡nh tranh",
            "canh tranh",
            "benchmark",
            "market",
            "ngÃ nh",
            "nganh",
        )
        return route in {"sql", "hybrid"} or any(keyword in normalized for keyword in market_keywords)

    def _detect_artifact_request(self, user_query: str) -> str | None:
        normalized = self._normalize_text(user_query)
        chart_keywords = (
            "biá»ƒu Ä‘á»“",
            "bieu do",
            "chart",
            "dashboard",
            "visual",
            "trá»±c quan",
            "truc quan",
            "báº£ng sá»‘ liá»‡u",
            "bang so lieu",
            "xuáº¥t báº£ng",
            "xuat bang",
        )
        document_keywords = (
            "brief",
            "ká»‹ch báº£n",
            "kich ban",
            "script",
            "tÃ i liá»‡u",
            "tai lieu",
            "document",
            "báº£n tháº£o",
            "ban thao",
            "proposal",
        )
        if any(keyword in normalized for keyword in chart_keywords):
            return "chart"
        if any(keyword in normalized for keyword in document_keywords):
            return "document"
        return None

    def _build_chat_response(
        self,
        route_trace: dict[str, Any],
        outputs: dict[str, str],
        artifact_type: str | None,
    ) -> str:
        route = route_trace.get("route", "hybrid")
        route_label = {
            "sql": "SQL",
            "vector": "Vector Search",
            "hybrid": "Hybrid",
        }.get(route, route.upper())
        synthesis = (outputs.get("Insight Synthesizer Agent") or "").strip()
        lines = [
            "### Pháº£n há»“i nhanh",
            f"- Luá»“ng xá»­ lÃ½: **{route_label}**.",
        ]
        if route_trace.get("sql_query"):
            lines.append("- Dá»¯ liá»‡u Ä‘Ã£ Ä‘Æ°á»£c Ä‘á»‘i chiáº¿u tá»« SQLite marketing vá»›i guardrail chá»‰-Ä‘á»c.")
        if route_trace.get("vector_evidence"):
            lines.append("- Há»‡ thá»‘ng Ä‘Ã£ tham chiáº¿u tri thá»©c thÆ°Æ¡ng hiá»‡u ná»™i bá»™ tá»« ChromaDB.")
        if synthesis:
            lines.extend(line for line in synthesis.splitlines() if line.strip())
        if artifact_type == "chart":
            lines.append("- MÃ¬nh Ä‘Ã£ Ä‘Ã­nh kÃ¨m artifact trá»±c quan á»Ÿ panel bÃªn pháº£i Ä‘á»ƒ báº¡n xem sá»‘ liá»‡u nhanh hÆ¡n.")
        elif artifact_type == "document":
            lines.append("- MÃ¬nh Ä‘Ã£ Ä‘Ã­nh kÃ¨m báº£n tháº£o ná»™i dung á»Ÿ panel bÃªn pháº£i Ä‘á»ƒ báº¡n tiáº¿p tá»¥c chá»‰nh sá»­a.")
        return "\n".join(lines)

    def _build_chart_artifact(
        self,
        run_id: str,
        metrics: dict[str, Any],
        recommendations: list[Any],
        insights: list[str],
    ) -> ArtifactPayload:
        dashboard = self._build_dashboard(
            run_id=run_id,
            metrics=metrics,
            agent_status=self.state.agent_status,
            insights=insights,
            recommendations=recommendations,
        )
        selected_charts = {
            key: value
            for key, value in dashboard.charts.items()
            if key in {"revenue_by_campaign", "product_sales_ranking", "campaign_roi", "sales_trend"}
        }
        return ArtifactPayload(
            type="chart",
            title="Báº£ng Ä‘iá»u khiá»ƒn marketing theo yÃªu cáº§u",
            markdown="### TÃ³m táº¯t trá»±c quan\n- CÃ¡c biá»ƒu Ä‘á»“ bÃªn dÆ°á»›i táº­p trung vÃ o doanh thu, sáº£n pháº©m, ROI vÃ  xu hÆ°á»›ng bÃ¡n hÃ ng.",
            kpi_cards=dashboard.kpi_cards[:4],
            charts=selected_charts,
            meta={"run_id": run_id},
        )

    def _build_document_fallback(
        self,
        user_query: str,
        route_trace: dict[str, Any],
        outputs: dict[str, str],
    ) -> str:
        sections = [
            "# TÃ i liá»‡u marketing theo yÃªu cáº§u",
            "",
            "## Má»¥c tiÃªu",
            f"- YÃªu cáº§u gá»‘c: {user_query}",
            "",
            "## CÄƒn cá»© dá»¯ liá»‡u",
        ]
        if route_trace.get("sql_evidence"):
            sections.append("- ÄÃ£ tham chiáº¿u dá»¯ liá»‡u hiá»‡u suáº¥t vÃ  doanh thu tá»« SQLite marketing.")
        if route_trace.get("vector_evidence"):
            sections.append("- ÄÃ£ tham chiáº¿u tone-of-voice vÃ  tri thá»©c thÆ°Æ¡ng hiá»‡u ná»™i bá»™ tá»« ChromaDB.")
        sections.extend(
            [
                "",
                "## Báº£n tháº£o Ä‘á» xuáº¥t",
                outputs.get("Insight Synthesizer Agent", "Dá»¯ liá»‡u chÆ°a Ä‘á»§ Ä‘á»ƒ táº¡o báº£n tháº£o hoÃ n chá»‰nh."),
            ]
        )
        return "\n".join(sections)

    def _build_document_artifact(
        self,
        run_id: str,
        user_query: str,
        route_trace: dict[str, Any],
        outputs: dict[str, str],
    ) -> ArtifactPayload:
        prompt = (
            "Báº¡n Ä‘ang soáº¡n má»™t tÃ i liá»‡u marketing theo yÃªu cáº§u ngÆ°á»i dÃ¹ng. "
            "HÃ£y viáº¿t báº±ng tiáº¿ng Viá»‡t, sáº¡ch, gá»n, dÃ¹ng Markdown dá»… Ä‘á»c. "
            "Chá»‰ táº­p trung vÃ o ná»™i dung thá»±c thi trá»±c tiáº¿p, khÃ´ng viáº¿t lan man, khÃ´ng quÃ¡ 350 tá»«.\n\n"
            f"YÃªu cáº§u ngÆ°á»i dÃ¹ng: {user_query}\n"
            f"Ngá»¯ cáº£nh Ä‘á»‹nh tuyáº¿n: {json.dumps(route_trace, ensure_ascii=False)}\n"
            f"Tá»•ng há»£p chiáº¿n lÆ°á»£c: {outputs.get('Insight Synthesizer Agent', '')}\n"
            f"PhÃ¢n tÃ­ch sáº£n pháº©m: {outputs.get('Product Strategy Agent', '')}\n"
            f"PhÃ¢n tÃ­ch chiáº¿n dá»‹ch: {outputs.get('Campaign Performance Agent', '')}\n"
        )
        document_result = self.router.complete(
            agent_name="Artifact Composer Agent",
            system_prompt=(
                "Báº¡n lÃ  chuyÃªn gia biÃªn soáº¡n tÃ i liá»‡u marketing. "
                "Chá»‰ tráº£ vá» Markdown thuáº§n báº±ng tiáº¿ng Viá»‡t, khÃ´ng bá»c code fence. "
                "Náº¿u evidence khÃ´ng Ä‘á»§ thÃ¬ ghi rÃµ dá»¯ liá»‡u chÆ°a Ä‘á»§ thay vÃ¬ bá»‹a thÃªm."
            ),
            user_prompt=prompt,
            fallback_builder=lambda: self._build_document_fallback(user_query, route_trace, outputs),
        )
        self._set_agent_status(
            "Artifact Composer Agent",
            "completed",
            summary="ÄÃ£ táº¡o tÃ i liá»‡u theo yÃªu cáº§u.",
            provider=document_result.provider,
            model=document_result.model,
            latency_ms=document_result.latency_ms,
            error=document_result.error,
        )
        self._log_agent(run_id, "Artifact Composer Agent", "completed", "On-demand document artifact generated.")
        self._log_reasoning(run_id, "Artifact Composer Agent", document_result.reasoning_content)
        return ArtifactPayload(
            type="document",
            title="TÃ i liá»‡u marketing theo yÃªu cáº§u",
            markdown=document_result.content.strip(),
            meta={"run_id": run_id, "source": "on-demand"},
        )

    def _log_reasoning(self, run_id: str, agent_name: str, reasoning_content: str | None) -> None:
        if reasoning_content:
            self._log_agent(run_id, agent_name, "reasoning", reasoning_content)

    async def _run_parallel_foundation_agents(
        self,
        metrics: dict[str, Any],
        active_query: str,
        search_results: list[dict[str, Any]],
        routed_context: str,
    ) -> tuple[Any, Any]:
        task_sql_analysis = asyncio.to_thread(self.agents.run_data_analyst, metrics, routed_context)
        task_market_research = asyncio.to_thread(self.agents.run_market_research, active_query, search_results, routed_context)
        return await asyncio.gather(task_sql_analysis, task_market_research)

    async def _run_parallel_strategy_agents(
        self,
        metrics: dict[str, Any],
        routed_context: str,
    ) -> tuple[Any, Any]:
        task_campaign = asyncio.to_thread(self.agents.run_campaign_performance, metrics, routed_context)
        task_product = asyncio.to_thread(self.agents.run_product_strategy, metrics, routed_context)
        return await asyncio.gather(task_campaign, task_product)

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
                response_markdown=None,
                artifact=None,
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
            artifact_type = self._detect_artifact_request(active_query)
            self.state.route_trace = {
                "route": route_evidence.route,
                "user_query": route_evidence.user_query,
                "sql_query": route_evidence.sql_query,
                "sql_evidence": route_evidence.sql_evidence,
                "vector_evidence": route_evidence.vector_evidence,
            }
            self._save_state()

            search_results: list[dict[str, Any]] = []
            if self._needs_web_search(active_query, route_evidence.route):
                search_results = self.search_tool.search(f"{active_query} technology trends and smartphone market")

            outputs: dict[str, str] = {}
            outputs["Router Agent"] = routed_context
            self._log_agent(run_id, "Router Agent", "completed", routed_context)

            self._set_agent_status("Data Analyst Agent", "running")
            self._set_agent_status("Market Research Agent", "running")
            data_result, research_result = asyncio.run(
                self._run_parallel_foundation_agents(
                    metrics=metrics,
                    active_query=active_query,
                    search_results=search_results,
                    routed_context=routed_context,
                )
            )
            outputs["Data Analyst Agent"] = data_result.content
            self._set_agent_status("Data Analyst Agent", "completed", summary=data_result.content[:180], provider=data_result.provider, model=data_result.model, latency_ms=data_result.latency_ms, error=data_result.error)
            self._log_agent(run_id, "Data Analyst Agent", "completed", outputs["Data Analyst Agent"])
            self._log_reasoning(run_id, "Data Analyst Agent", data_result.reasoning_content)
            outputs["Market Research Agent"] = research_result.content
            self._set_agent_status("Market Research Agent", "completed", summary=research_result.content[:180], provider=research_result.provider, model=research_result.model, latency_ms=research_result.latency_ms, error=research_result.error)
            self._log_agent(run_id, "Market Research Agent", "completed", outputs["Market Research Agent"])
            self._log_reasoning(run_id, "Market Research Agent", research_result.reasoning_content)

            self._set_agent_status("Campaign Performance Agent", "running")
            self._set_agent_status("Product Strategy Agent", "running")
            campaign_result, product_result = asyncio.run(
                self._run_parallel_strategy_agents(
                    metrics=metrics,
                    routed_context=routed_context,
                )
            )
            outputs["Campaign Performance Agent"] = campaign_result.content
            self._set_agent_status("Campaign Performance Agent", "completed", summary=campaign_result.content[:180], provider=campaign_result.provider, model=campaign_result.model, latency_ms=campaign_result.latency_ms, error=campaign_result.error)
            self._log_agent(run_id, "Campaign Performance Agent", "completed", outputs["Campaign Performance Agent"])
            self._log_reasoning(run_id, "Campaign Performance Agent", campaign_result.reasoning_content)
            outputs["Product Strategy Agent"] = product_result.content
            self._set_agent_status("Product Strategy Agent", "completed", summary=product_result.content[:180], provider=product_result.provider, model=product_result.model, latency_ms=product_result.latency_ms, error=product_result.error)
            self._log_agent(run_id, "Product Strategy Agent", "completed", outputs["Product Strategy Agent"])
            self._log_reasoning(run_id, "Product Strategy Agent", product_result.reasoning_content)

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
            self._log_reasoning(run_id, "Insight Synthesizer Agent", insight_result.reasoning_content)

            recommendations = self.agents.build_recommendations(metrics)
            insights = [
                outputs["Data Analyst Agent"],
                outputs["Market Research Agent"],
                outputs["Campaign Performance Agent"],
                outputs["Product Strategy Agent"],
                outputs["Insight Synthesizer Agent"],
            ]

            artifact_payload: ArtifactPayload | None = None
            if artifact_type == "chart":
                artifact_payload = self._build_chart_artifact(
                    run_id=run_id,
                    metrics=metrics,
                    recommendations=recommendations,
                    insights=insights,
                )
                self._log_agent(run_id, "Artifact Composer Agent", "completed", "On-demand chart artifact generated.")
            elif artifact_type == "document":
                self._set_agent_status("Artifact Composer Agent", "running")
                artifact_payload = self._build_document_artifact(
                    run_id=run_id,
                    user_query=active_query,
                    route_trace=self.state.route_trace,
                    outputs=outputs,
                )

            response_markdown = self._build_chat_response(
                route_trace=self.state.route_trace,
                outputs=outputs,
                artifact_type=artifact_type,
            )

            signals_written = self._ensure_signal_updates(response_markdown, run_id)
            duration_seconds = time.perf_counter() - started
            completed_at = datetime.utcnow()
            report_markdown = self.report_exporter.sanitize_report_markdown(
                self.report_exporter.build_report(
                    run_id=run_id,
                    metrics=metrics,
                    agent_outputs=outputs,
                    search_results=search_results,
                    recommendations=recommendations,
                )
            )
            agent_logs_payload = [
                entry.model_dump(mode="json")
                for entry in self.agent_logs
                if entry.run_id == run_id
            ]

            self.state.status = "COMPLETED"
            self.state.completed_at = completed_at
            self.state.error = None
            self.state.response_markdown = response_markdown
            self.state.artifact = artifact_payload
            dashboard_payload = self._build_dashboard(
                run_id=run_id,
                metrics=metrics,
                agent_status=self.state.agent_status,
                insights=insights,
                recommendations=recommendations,
            )
            saved_paths = self.repository.save_run_artifacts(
                run_id=run_id,
                dashboard_data=dashboard_payload.model_dump(mode="json"),
                report_markdown=report_markdown,
                agent_logs=agent_logs_payload,
                response_markdown=response_markdown,
                artifact_payload=artifact_payload.model_dump(mode="json") if artifact_payload else None,
            )
            self.state.report_path = saved_paths["report_path"]
            self.state.dashboard_path = saved_paths["dashboard_path"]
            self._save_state()

            log_run(
                run_id=run_id,
                market_topic=market_topic,
                report_filename=Path(saved_paths["report_path"]).name,
                report_length=len(report_markdown),
                qa_passed=True,
                signals_written=signals_written,
                duration_seconds=duration_seconds,
            )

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
        target_run = run_id
        if not target_run:
            if self.state.status == "COMPLETED" and self.state.run_id:
                target_run = self.state.run_id
            else:
                latest = self._latest_persisted_run()
                target_run = latest["run_id"] if latest else self.state.run_id
        if not target_run:
            return DashboardData(
                kpi_cards=[],
                charts={},
                agent_status=[],
                insights=[],
                recommendations=[],
                last_run={},
                route_trace={},
            ).model_dump(mode="json")

        dashboard_payload = self._load_dashboard_payload(target_run)
        if dashboard_payload:
            return dashboard_payload

        if self.state.run_id == target_run and self.state.artifact and self.state.artifact.type == "chart":
            return DashboardData(
                kpi_cards=self.state.artifact.kpi_cards,
                charts=self.state.artifact.charts,
                agent_status=self.state.agent_status,
                insights=[self.state.response_markdown] if self.state.response_markdown else [],
                recommendations=[],
                last_run={
                    "run_id": target_run,
                    "status": self.state.status,
                    "started_at": self.state.started_at.isoformat() if self.state.started_at else None,
                    "completed_at": self.state.completed_at.isoformat() if self.state.completed_at else None,
                    "report_path": None,
                },
                route_trace=self.state.route_trace,
            ).model_dump(mode="json")

        return DashboardData(
            kpi_cards=[],
            charts={},
            agent_status=self.state.agent_status,
            insights=[self.state.response_markdown] if self.state.response_markdown else [],
            recommendations=[],
            last_run={"run_id": target_run, "status": self.state.status},
            route_trace=self.state.route_trace,
        ).model_dump(mode="json")

    def get_run_history(self, limit: int = 20) -> list[dict[str, Any]]:
        runs = self.repository.list_runs(limit=limit)
        current_run = None
        if self.state.run_id and self.state.status in {"COMPLETED", "FAILED"}:
            current_run = {
                "run_id": self.state.run_id,
                "status": self.state.status,
                "started_at": self.state.started_at.isoformat() if self.state.started_at else None,
                "completed_at": self.state.completed_at.isoformat() if self.state.completed_at else None,
                "report_path": self.state.report_path,
                "dashboard_path": self.state.dashboard_path,
                "report_exists": bool(self.state.report_path and Path(self.state.report_path).exists()),
            }
        if current_run and not any(item["run_id"] == current_run["run_id"] for item in runs):
            runs.insert(0, current_run)
        return runs[:limit]

