from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable

from src.core.reporting import format_currency
from src.core.utils.string_cleaner import clean_display_text
from src.core.schemas import AgentStatus, ArtifactPayload, DashboardData, KPIValue
from src.core.fallbacks.document_fallback import get_document_fallback


def build_kpi_cards(metrics: dict[str, Any]) -> list[KPIValue]:
    """Compile dictionary of marketing metrics into clean KPIValue schema list."""
    missing = metrics.get("unavailable_metrics", {})
    return [
        KPIValue(
            key="revenue",
            label="Doanh thu",
            value=metrics["revenue"],
            display_value=format_currency(metrics["revenue"]),
            unit="VND",
            description="Tổng doanh thu chuỗi trong 2 năm (07/2024–07/2026).",
        ),
        KPIValue(
            key="units_sold",
            label="Số lượng bán",
            value=metrics["units_sold"],
            display_value=f"{metrics['units_sold']:,}",
            description=f"Tổng số máy bán ra trong 2 năm 07/2024–07/2026 (ASP: {format_currency(metrics.get('ASP'))}).",
        ),
        KPIValue(
            key="profit",
            label="Doanh thu sau MKT (Chưa trừ COGS)",
            value=metrics["profit"],
            display_value=format_currency(metrics["profit"]),
            unit="VND",
            description="Doanh thu trừ ngân sách MKT (chưa trừ giá vốn COGS ~88–92%, không phải lợi nhuận ròng).",
        ),
        KPIValue(
            key="conversion_rate",
            label="Tỷ lệ chuyển đổi / Reach",
            value=metrics["conversion_rate"],
            display_value=f"{(metrics['conversion_rate'] or 0):.2%}",
            description="Tỷ lệ conversions / cumulative reach (khác với click CVR hay session CVR).",
        ),
        KPIValue(
            key="roas",
            label="ROAS (Proxy)",
            value=metrics["ROAS"],
            display_value=f"{(metrics['ROAS'] or 0):.2f}x",
            description="Doanh thu phân bổ đơn chạm chia cho ngân sách chiến dịch (proxy).",
        ),
        KPIValue(
            key="roi",
            label="ROI (Proxy)",
            value=metrics["ROI"],
            display_value=f"{(metrics['ROI'] or 0):.2f}x",
            description="Proxy (Doanh thu phân bổ đơn chạm - Ngân sách) / Ngân sách (chưa tính giá vốn COGS).",
        ),
        KPIValue(
            key="ctr",
            label="CTR",
            value=None,
            display_value="N/A (Unsupported)",
            status="missing",
            description="Không hỗ trợ: dữ liệu hiện tại thiếu cột clicks và impressions.",
        ),
        KPIValue(
            key="cpc",
            label="CPC",
            value=None,
            display_value="N/A (Unsupported)",
            status="missing",
            description="Không hỗ trợ: dữ liệu hiện tại thiếu cột clicks và chi phí quảng cáo thực chi.",
        ),
    ]


def build_dashboard(
    run_id: str,
    metrics: dict[str, Any],
    agent_status: list[AgentStatus],
    insights: list[str],
    recommendations: list[Any],
    pipeline_status: str,
    started_at: datetime | None,
    completed_at: datetime | None,
    report_path: str | None,
    route_trace: dict[str, Any],
    citations: list[dict[str, Any]] | None = None,
    abstention: dict[str, Any] | None = None,
    retrieval_trace: dict[str, Any] | None = None,
) -> DashboardData:
    """Builds DashboardData response schema combining metrics, charts and status."""
    product_labels = list(metrics.get("product_units", {}).keys())[:8]
    product_units = [metrics["product_units"][label] for label in product_labels]
    campaign_labels = [row["campaign_name"] for row in metrics["campaign_success_score"]["top_campaigns"]]
    campaign_scores = [row["campaign_success_score"] for row in metrics["campaign_success_score"]["top_campaigns"]]
    revenue_by_campaign_labels = [row["campaign_name"] for row in metrics["campaign_sales"][:8]]
    revenue_by_campaign_values = [round(row["revenue"], 2) for row in metrics["campaign_sales"][:8]]
    sales_trend_labels = list(metrics.get("monthly_revenue", {}).keys())
    sales_trend_values = list(metrics.get("monthly_revenue", {}).values())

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
            "meta": {
                "portfolio_asp": metrics.get("ASP"),
                "asp_display": format_currency(metrics.get("ASP")),
                "aov_status": "UNSUPPORTED",
            },
        },
        "channel_performance": {
            "chart_type": "radar",
            "title": "Hiệu quả kênh (Toàn bộ kênh)",
            "labels": list(metrics.get("channel_revenue", {}).keys()) or [row["channel"] for row in metrics["campaign_success_score"]["top_campaigns"]],
            "datasets": [
                {
                    "label": "ROI (Proxy)",
                    "data": [vals["avg_roi"] for vals in metrics.get("channel_revenue", {}).values()]
                    if metrics.get("channel_revenue")
                    else [row["roi"] for row in metrics["campaign_success_score"]["top_campaigns"]],
                    "borderColor": "#818cf8",
                },
                {
                    "label": "Chuyển đổi",
                    "data": [vals["conversions"] for vals in metrics.get("channel_revenue", {}).values()]
                    if metrics.get("channel_revenue")
                    else [row["conversions"] for row in metrics["campaign_success_score"]["top_campaigns"]],
                    "borderColor": "#c084fc",
                },
            ],
            "meta": {"channel_count": len(metrics.get("channel_revenue", {}))},
        },
        "region_breakdown": {
            "chart_type": "bar",
            "title": "Doanh thu theo khu vực",
            "labels": list(metrics.get("region_revenue", {}).keys()),
            "datasets": [
                {
                    "label": "Doanh thu (VND)",
                    "data": list(metrics.get("region_revenue", {}).values()),
                    "backgroundColor": "#34d399",
                },
                {
                    "label": "Số lượng bán",
                    "data": [metrics.get("region_units", {}).get(r, 0) for r in metrics.get("region_revenue", {}).keys()],
                    "backgroundColor": "#38bdf8",
                },
            ],
            "meta": {"region_count": len(metrics.get("region_revenue", {}))},
        },
    }

    normalized_recs: list[Any] = []
    conf_map = {"high": "Cao", "medium-high": "Trung bình - Cao", "medium high": "Trung bình - Cao", "medium": "Trung bình", "low": "Thấp"}
    for rec in recommendations or []:
        if hasattr(rec, "model_copy"):
            raw_conf = str(getattr(rec, "confidence_level", "") or "").strip()
            vi_conf = conf_map.get(raw_conf.lower(), raw_conf)
            normalized_recs.append(rec.model_copy(update={"confidence_level": vi_conf}))
        elif isinstance(rec, dict):
            raw_conf = str(rec.get("confidence_level") or "").strip()
            normalized_recs.append({**rec, "confidence_level": conf_map.get(raw_conf.lower(), raw_conf)})
        else:
            normalized_recs.append(rec)

    return DashboardData(
        kpi_cards=build_kpi_cards(metrics),
        charts=charts,
        agent_status=agent_status,
        insights=insights,
        recommendations=normalized_recs,
        last_run={
            "run_id": run_id,
            "status": pipeline_status,
            "started_at": started_at.isoformat() if started_at else None,
            "completed_at": completed_at.isoformat() if completed_at else None,
            "report_path": report_path,
        },
        route_trace=route_trace,
        citations=list(citations or []),
        abstention=abstention,
        retrieval_trace=retrieval_trace,
    )


def build_chart_artifact(
    run_id: str,
    metrics: dict[str, Any],
    recommendations: list[Any],
    insights: list[str],
    agent_status: list[AgentStatus],
    pipeline_status: str,
    started_at: datetime | None,
    completed_at: datetime | None,
    report_path: str | None,
    route_trace: dict[str, Any],
) -> ArtifactPayload:
    """Build ArtifactPayload containing KPIs and charts for dashboard panels."""
    dashboard = build_dashboard(
        run_id=run_id,
        metrics=metrics,
        agent_status=agent_status,
        insights=insights,
        recommendations=recommendations,
        pipeline_status=pipeline_status,
        started_at=started_at,
        completed_at=completed_at,
        report_path=report_path,
        route_trace=route_trace,
    )
    selected_charts = {
        key: value
        for key, value in dashboard.charts.items()
        if key in {"revenue_by_campaign", "product_sales_ranking", "campaign_roi", "sales_trend"}
    }
    return ArtifactPayload(
        type="chart",
        title="Bảng điều khiển marketing theo yêu cầu",
        markdown="### Tóm tắt trực quan\n- Các biểu đồ bên dưới tập trung vào doanh thu, sản phẩm, ROI (Proxy) và xu hướng bán hàng.",
        kpi_cards=dashboard.kpi_cards[:4],
        charts=selected_charts,
        meta={"run_id": run_id},
    )


def build_document_artifact(
    run_id: str,
    user_query: str,
    route_trace: dict[str, Any],
    outputs: dict[str, str],
    model_router: Any,
    set_agent_status_fn: Callable[..., None],
    log_agent_fn: Callable[[str, str, str, str], None],
    log_reasoning_fn: Callable[[str, str, str | None], None],
    prompt_registry: Any | None = None,
    language_instruction: str = "",
) -> ArtifactPayload:
    """Generates the marketing brief document artifact using PromptRegistry and LLM router."""
    from src.core.prompts import PromptRegistry

    registry = prompt_registry or PromptRegistry()
    system_prompt, user_prompt, tpl = registry.render(
        "document_artifact_composer",
        user_query=user_query,
        route_trace_json=json.dumps(route_trace, ensure_ascii=False),
        insight_summary=outputs.get("Insight Synthesizer Agent", ""),
        product_summary=outputs.get("Product Strategy Agent", ""),
        campaign_summary=outputs.get("Campaign Performance Agent", ""),
    )
    document_result = model_router.complete(
        agent_name="Artifact Composer Agent",
        system_prompt=f"{system_prompt}\n{language_instruction}" if language_instruction else system_prompt,
        user_prompt=user_prompt,
        fallback_builder=lambda: get_document_fallback(user_query, route_trace, outputs),
        task_type=tpl.task,
        prompt_version=tpl.version,
    )
    set_agent_status_fn(
        "Artifact Composer Agent",
        "completed",
        summary="Đã tạo tài liệu theo yêu cầu.",
        provider=document_result.provider,
        model=document_result.model,
        latency_ms=document_result.latency_ms,
        error=document_result.error,
        prompt_version=document_result.prompt_version,
        attempts=document_result.attempts,
        error_type=document_result.error_type,
    )
    log_agent_fn(run_id, "Artifact Composer Agent", "completed", "On-demand document artifact generated.")
    log_reasoning_fn(run_id, "Artifact Composer Agent", document_result.reasoning_content)
    return ArtifactPayload(
        type="document",
        title="Executive Marketing Brief",
        markdown=clean_display_text(document_result.content),
        meta={"run_id": run_id, "source": "on-demand"},
    )
