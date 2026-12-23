from __future__ import annotations

import html
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import fitz
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from pydantic import BaseModel, Field

from src.core.metrics import MetricsTool


class PriorityActionItem(BaseModel):
    action: str
    owner: str = "Marketing & Growth"
    target_kpi: str = ""
    timeline: str = "Quý tới"


class ExecutivePdfBrief(BaseModel):
    executive_summary: list[str] = Field(default_factory=list)
    campaign_commentary: str = ""
    sku_analysis: str = ""
    risks_and_limits: list[str] = Field(default_factory=list)
    priority_actions: list[PriorityActionItem] = Field(default_factory=list)


_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]


def _resolve_unicode_fonts() -> tuple[Path, Path]:
    for reg, bold in _FONT_CANDIDATES:
        reg_path = Path(reg)
        bold_path = Path(bold)
        if reg_path.is_file():
            return reg_path, (bold_path if bold_path.is_file() else reg_path)
    fallback = Path(font_manager.findfont("DejaVu Sans"))
    return fallback, fallback


def _strip_markdown_artifacts(text: str) -> str:
    cleaned = str(text or "").replace("\r\n", "\n")
    cleaned = re.sub(r"<<<\s*(?:BEGIN|END)_UNTRUSTED_DATA\b[^>\n]*>>>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\[CIT:\s*[^\]]+\]", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"```[\s\S]*?```", "", cleaned)
    cleaned = re.sub(r"^\s*#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _esc(value: Any) -> str:
    return html.escape(_strip_markdown_artifacts("" if value is None else str(value)), quote=True)


def _fmt_vi_decimal(value: Any, decimals: int = 2) -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "N/A"
    formatted = f"{num:,.{decimals}f}"
    return formatted.replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_vnd(value: Any) -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "Không khả dụng"
    abs_num = abs(num)
    if abs_num >= 1e12:
        return f"{_fmt_vi_decimal(num / 1e12, 2)} nghìn tỷ VND"
    if abs_num >= 1e9:
        return f"{_fmt_vi_decimal(num / 1e9, 2)} tỷ VND"
    if abs_num >= 1e6:
        return f"{_fmt_vi_decimal(num / 1e6, 2)} triệu VND"
    return f"{_fmt_vi_decimal(num, 0)} VND"


def _fmt_int(value: Any) -> str:
    try:
        return f"{int(round(float(value))):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "N/A"


def _wrap_region_label(label: str) -> str:
    mapping = {
        "Đồng bằng sông Hồng": "ĐB sông Hồng",
        "Đông Nam Bộ": "Đông Nam Bộ",
        "Bắc Trung Bộ và Duyên hải miền Trung": "BTB & DH\nmiền Trung",
        "Đồng bằng sông Cửu Long": "ĐB sông\nCửu Long",
        "Trung du và miền núi phía Bắc": "TD & MN\nphía Bắc",
        "Tây Nguyên": "Tây Nguyên",
    }
    if label in mapping:
        return mapping[label]
    if len(label) > 18 and " " in label:
        mid = len(label) // 2
        idx = label.find(" ", mid - 4)
        if idx > 0:
            return label[:idx] + "\n" + label[idx + 1 :]
    return label


def _wrap_campaign_label(label: str) -> str:
    text = str(label or "").strip()
    if len(text) <= 26 or " " not in text:
        return text[:38]
    mid = min(26, len(text) // 2 + 4)
    split_idx = text.rfind(" ", 10, mid + 4)
    if split_idx <= 0:
        split_idx = text.find(" ", 14)
    if split_idx > 0:
        second = text[split_idx + 1 :].strip()
        if len(second) > 26:
            second = second[:23].rstrip() + "..."
        return text[:split_idx] + "\n" + second
    return text[:26]


def _detect_partial_months(sales_rows: list[dict[str, Any]]) -> dict[str, Any]:
    days_by_ym: dict[str, set[str]] = {}
    for row in sales_rows:
        dt = str(row.get("launch_date") or "").strip()
        if len(dt) >= 10:
            ym = dt[:7]
            days_by_ym.setdefault(ym, set()).add(dt[:10])
    if not days_by_ym:
        return {"note": "", "first_partial": False, "last_partial": False}
    sorted_yms = sorted(days_by_ym.keys())
    first_partial = len(days_by_ym[sorted_yms[0]]) < 25
    last_partial = len(sorted_yms) > 1 and len(days_by_ym[sorted_yms[-1]]) < 25
    partials: list[str] = []
    if first_partial:
        partials.append(f"{sorted_yms[0]} ({len(days_by_ym[sorted_yms[0]])} ngày)")
    if last_partial:
        partials.append(f"{sorted_yms[-1]} ({len(days_by_ym[sorted_yms[-1]])} ngày)")
    note = f"Lưu ý: {' và '.join(partials)} là tháng thiếu ngày (partial month)." if partials else ""
    return {"note": note, "first_partial": first_partial, "last_partial": last_partial}


def _render_charts_png(
    charts: dict[str, Any],
    font_path: Path,
    *,
    partial_info: dict[str, Any] | None = None,
    channel_counts: dict[str, int] | None = None,
    paid_campaigns: list[dict[str, Any]] | None = None,
    organic_rev: float = 0.0,
    total_rev: float = 0.0,
) -> dict[str, bytes]:
    font_manager.fontManager.addfont(str(font_path))
    prop = font_manager.FontProperties(fname=str(font_path))
    plt.rcParams["font.family"] = prop.get_name()
    plt.rcParams["axes.unicode_minus"] = False

    rendered: dict[str, bytes] = {}
    partial = partial_info or {}

    def _save_fig(fig: plt.Figure, key: str) -> None:
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=180, bbox_inches="tight", facecolor="#ffffff")
        plt.close(fig)
        rendered[key] = buf.getvalue()

    region_chart = charts.get("region_breakdown") or {}
    if region_chart.get("labels") and region_chart.get("datasets"):
        labels = [_wrap_region_label(str(lbl)) for lbl in region_chart["labels"]]
        revs = [float(v or 0) / 1e9 for v in (region_chart["datasets"][0].get("data") or [])]
        fig, ax = plt.subplots(figsize=(6.4, 1.85), facecolor="#ffffff")
        bars = ax.bar(labels, revs, color="#2563EB", width=0.5)
        ax.set_title("Doanh thu theo Khu vực (tỷ VND)", fontsize=9.5, fontweight="bold", color="#0F172A", pad=8)
        ax.set_ylabel("Tỷ VND", fontsize=8, color="#475569")
        ax.tick_params(axis="x", labelsize=7.8, colors="#334155")
        ax.tick_params(axis="y", labelsize=7.8, colors="#475569")
        ax.set_ylim(0, max(revs or [1]) * 1.18)
        ax.grid(axis="y", linestyle="--", alpha=0.35, color="#CBD5E1")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        for bar, val in zip(bars, revs):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                _fmt_vi_decimal(val, 1),
                ha="center",
                va="bottom",
                fontsize=7.2,
                color="#0F172A",
            )
        _save_fig(fig, "chart_region.png")

    channel_chart = charts.get("channel_performance") or {}
    if channel_chart.get("labels") and channel_chart.get("datasets"):
        raw_pairs = list(
            zip(
                [str(lbl) for lbl in channel_chart["labels"]],
                [float(v or 0) for v in (channel_chart["datasets"][0].get("data") or [])],
            )
        )
        raw_pairs.sort(key=lambda item: item[1], reverse=True)
        counts = channel_counts or {}
        labels = [f"{lbl} (n={counts[lbl]})" if lbl in counts else lbl for lbl, _ in raw_pairs]
        vals = [val for _, val in raw_pairs]
        bar_colors = ["#047857" if idx == 0 else "#10B981" for idx in range(len(vals))]
        fig, ax = plt.subplots(figsize=(6.4, 2.0), facecolor="#ffffff")
        y_pos = list(range(len(labels)))
        bars = ax.barh(y_pos, vals, color=bar_colors, height=0.58)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=7.8, color="#334155")
        ax.invert_yaxis()
        ax.set_title("ROI TB (Proxy) theo Kênh truyền thông (x)", fontsize=9.5, fontweight="bold", color="#0F172A", pad=8)
        ax.set_xlabel("ROI TB (Proxy, đơn vị: x)", fontsize=8, color="#475569")
        ax.set_xlim(0, max(vals or [1]) * 1.18)
        ax.tick_params(axis="x", labelsize=7.8, colors="#475569")
        ax.grid(axis="x", linestyle="--", alpha=0.35, color="#CBD5E1")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        for bar, val in zip(bars, vals):
            ax.text(
                bar.get_width() + max(vals or [1]) * 0.015,
                bar.get_y() + bar.get_height() / 2,
                f"{_fmt_vi_decimal(val, 2)}x",
                va="center",
                ha="left",
                fontsize=7.3,
                color="#0F172A",
            )
        _save_fig(fig, "chart_channel.png")

    trend_chart = charts.get("sales_trend") or {}
    if trend_chart.get("labels") and trend_chart.get("datasets"):
        labels = [str(lbl) for lbl in trend_chart["labels"]]
        vals = [float(v or 0) / 1e9 for v in (trend_chart["datasets"][0].get("data") or [])]
        n_pts = len(labels)
        first_p = bool(partial.get("first_partial")) and n_pts >= 2
        last_p = bool(partial.get("last_partial")) and n_pts >= 3
        start_full = 1 if first_p else 0
        end_full = (n_pts - 1) if last_p else n_pts

        fig, ax = plt.subplots(figsize=(6.5, 2.5), facecolor="#ffffff")
        if end_full > start_full:
            x_full = list(range(start_full, end_full))
            y_full = vals[start_full:end_full]
            ax.plot(x_full, y_full, marker="o", markersize=3.8, linewidth=2, color="#2563EB", label="Tháng đủ ngày", zorder=3)
            ax.fill_between(x_full, y_full, color="#DBEAFE", alpha=0.45, zorder=1)
        if first_p:
            ax.plot([0, 1], [vals[0], vals[1]], linestyle="--", linewidth=1.6, color="#94A3B8", zorder=2)
            ax.plot(
                [0],
                [vals[0]],
                marker="o",
                markersize=5.2,
                markerfacecolor="#ffffff",
                markeredgecolor="#F59E0B",
                markeredgewidth=1.8,
                linestyle="None",
                label="Tháng thiếu ngày",
                zorder=4,
            )
        if last_p:
            ax.plot([n_pts - 2, n_pts - 1], [vals[-2], vals[-1]], linestyle="--", linewidth=1.6, color="#94A3B8", zorder=2)
            ax.plot(
                [n_pts - 1],
                [vals[-1]],
                marker="o",
                markersize=5.2,
                markerfacecolor="#ffffff",
                markeredgecolor="#F59E0B",
                markeredgewidth=1.8,
                linestyle="None",
                label=None if first_p else "Tháng thiếu ngày",
                zorder=4,
            )
        ax.set_title("Xu hướng Doanh thu theo Tháng (tỷ VND)", fontsize=10, fontweight="bold", color="#0F172A", pad=10)
        ax.set_ylabel("Tỷ VND", fontsize=8.5, color="#475569")
        step = max(1, n_pts // 8)
        tick_idxs = list(range(0, n_pts, step))
        if (n_pts - 1) not in tick_idxs:
            tick_idxs.append(n_pts - 1)
        ax.set_xticks(tick_idxs)
        ax.set_xticklabels([labels[i] for i in tick_idxs], fontsize=7.5, color="#334155", rotation=20)
        ax.tick_params(axis="y", labelsize=8, colors="#475569")
        ax.set_ylim(0, max(vals or [1]) * 1.15)
        ax.grid(axis="y", linestyle="--", alpha=0.35, color="#CBD5E1")
        if first_p or last_p:
            ax.legend(loc="upper left", frameon=False, fontsize=7.5, ncol=2)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        _save_fig(fig, "chart_trend.png")

    paid_rows = list(paid_campaigns or [])
    if not paid_rows:
        camp_chart = charts.get("revenue_by_campaign") or {}
        for lbl, val in zip(camp_chart.get("labels") or [], (camp_chart.get("datasets") or [{}])[0].get("data") or []):
            if "organic" in str(lbl).lower():
                if organic_rev <= 0:
                    organic_rev = float(val or 0)
            else:
                paid_rows.append({"campaign_name": str(lbl), "revenue": float(val or 0)})

    if paid_rows:
        top_paid = paid_rows[:8]
        labels = [_wrap_campaign_label(str(row["campaign_name"])) for row in top_paid]
        vals = [float(row["revenue"] or 0) / 1e9 for row in top_paid]
        fig, ax = plt.subplots(figsize=(6.8, 2.85), facecolor="#ffffff")
        y_pos = list(range(len(labels)))
        bars = ax.barh(y_pos, vals, color="#1D4ED8", height=0.58)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=7.3, color="#334155")
        ax.invert_yaxis()
        ax.set_title("Top Chiến dịch Trả phí theo Doanh thu (tỷ VND)", fontsize=10, fontweight="bold", color="#0F172A", pad=18)
        if organic_rev > 0:
            pct = (organic_rev / total_rev * 100) if total_rev > 0 else 0.0
            fig.text(
                0.5,
                0.91,
                f"Doanh thu tự nhiên (Organic / Unattributed): {_fmt_vi_decimal(organic_rev / 1e9, 1)} tỷ VND ({_fmt_vi_decimal(pct, 1)}% tổng doanh thu)",
                ha="center",
                fontsize=7.8,
                color="#475569",
            )
        ax.set_xlabel("Doanh thu phân bổ (tỷ VND)", fontsize=8.5, color="#475569")
        ax.set_xlim(0, max(vals or [1]) * 1.18)
        ax.tick_params(axis="x", labelsize=8, colors="#475569")
        ax.grid(axis="x", linestyle="--", alpha=0.35, color="#CBD5E1")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        for bar, val in zip(bars, vals):
            ax.text(
                bar.get_width() + max(vals or [1]) * 0.015,
                bar.get_y() + bar.get_height() / 2,
                f"{_fmt_vi_decimal(val, 1)} tỷ",
                va="center",
                ha="left",
                fontsize=7.3,
                color="#0F172A",
            )
        _save_fig(fig, "chart_campaigns.png")

    return rendered


def _build_deterministic_brief(
    metrics: dict[str, Any],
    recommendations: list[dict[str, Any]],
) -> ExecutivePdfBrief:
    rev = _fmt_vnd(metrics.get("revenue"))
    units = _fmt_int(metrics.get("units_sold"))
    asp = _fmt_vnd(metrics.get("ASP"))
    roas = metrics.get("ROAS")
    roi = metrics.get("ROI")
    best_prod = (metrics.get("best_selling_product") or {}).get("name", "N/A")
    worst_prod = (metrics.get("worst_selling_product") or {}).get("name", "N/A")
    best_camp = metrics.get("best_campaign") or {}
    worst_camp = metrics.get("worst_campaign") or {}

    summary = [
        f"Tổng doanh thu toàn chuỗi đạt {rev} với sản lượng {units} máy (giá bán trung bình ASP: {asp}).",
        f"Hiệu quả phân bổ đơn chạm đạt ROAS (Proxy) {_fmt_vi_decimal(roas or 0, 2)}x và ROI (Proxy) {_fmt_vi_decimal(roi or 0, 2)}x trước giá vốn COGS.",
        f"Sản phẩm dẫn đầu là {best_prod}; trong khi {worst_prod} là SKU cần ưu tiên điều chỉnh ưu đãi và kênh phân phối.",
    ]

    campaign_commentary = (
        f"Chiến dịch dẫn đầu hiện tại là {best_camp.get('campaign_name', 'N/A')} trên kênh "
        f"{best_camp.get('channel', 'N/A')} (ROI proxy {_fmt_vi_decimal(best_camp.get('roi', 0) or 0, 2)}x, "
        f"điểm hiệu quả {_fmt_vi_decimal(best_camp.get('campaign_success_score', 0) or 0, 1)}). Ngược lại, "
        f"{worst_camp.get('campaign_name', 'N/A')} ({worst_camp.get('channel', 'N/A')}) có hiệu suất thấp hơn "
        "và cần được rà soát lại thông điệp cũng như phân bổ ngân sách theo tuần."
    )

    sku_analysis = _strip_markdown_artifacts(
        metrics.get("product_focus_recommendation")
        or f"Đẩy mạnh {best_prod} làm SKU chủ lực và cải thiện {worst_prod} bằng gói ưu đãi phù hợp theo kênh."
    )

    risks = [
        "Các chỉ số cấp đơn hàng và lượt nhấn (AOV, CTR, CPC) hiện chưa khả dụng do schema dữ liệu chưa có order_id, clicks và impressions.",
        "Chỉ số Doanh thu sau MKT và ROI/ROAS đang tính theo mô hình Proxy, chưa khấu trừ giá vốn hàng bán (COGS ~88–92%).",
        "Tỷ lệ chuyển đổi trên Reach được tính theo lượt chuyển đổi trên độ phủ tích lũy, không tương đương click-through CVR.",
    ]

    actions: list[PriorityActionItem] = []
    for rec in recommendations[:3]:
        actions.append(
            PriorityActionItem(
                action=f"{rec.get('campaign_name', 'Chiến dịch ưu tiên')}: {rec.get('budget_suggestion', '')}".strip(": "),
                owner=f"Kênh {rec.get('channel', 'Đa kênh')}",
                target_kpi=str(rec.get("kpi_target") or rec.get("expected_impact") or "Tối ưu ROAS"),
                timeline=f"Tin cậy: {rec.get('confidence_level', 'Trung bình')}",
            )
        )
    if len(actions) < 3:
        best_prod_rev = _fmt_vnd((metrics.get("product_revenue") or {}).get(best_prod))
        best_camp_name = best_camp.get("campaign_name") or "chiến dịch dẫn đầu"
        best_camp_ch = best_camp.get("channel") or "đa kênh"
        best_camp_roi = _fmt_vi_decimal(best_camp.get("roi", 0) or 0, 2)
        worst_camp_name = worst_camp.get("campaign_name") or "chiến dịch hiệu suất thấp"
        worst_camp_ch = worst_camp.get("channel") or "đa kênh"
        fallback_pool = [
            PriorityActionItem(
                action=f"Tập trung ngân sách mở rộng SKU chủ lực {best_prod} (doanh thu {best_prod_rev}) trên các kênh chuyển đổi cao.",
                owner="Product & Growth",
                target_kpi="Duy trì tăng trưởng sản lượng",
                timeline="Quý tới",
            ),
            PriorityActionItem(
                action=f"Triển khai gói thu cũ đổi mới & trả góp 0% để kích cầu cho SKU bán chậm {worst_prod}.",
                owner="Retail & Pricing",
                target_kpi="Cải thiện tốc độ quay vòng tồn kho",
                timeline="30–60 ngày",
            ),
            PriorityActionItem(
                action=f"Nhân rộng ngân sách và mẫu sáng tạo của {best_camp_name} ({best_camp_ch}, ROI proxy {best_camp_roi}x).",
                owner=f"Kênh {best_camp_ch}",
                target_kpi=f"Giữ ROAS ≥ {_fmt_vi_decimal(metrics.get('ROAS') or 10, 1)}x",
                timeline="Ngay trong kỳ",
            ),
            PriorityActionItem(
                action=f"Rà soát lại tệp khách hàng, thông điệp và tái phân bổ ngân sách từ {worst_camp_name} ({worst_camp_ch}).",
                owner=f"Kênh {worst_camp_ch}",
                target_kpi="Giảm CPA thực tế",
                timeline="2 tuần tới",
            ),
        ]
        for item in fallback_pool:
            if len(actions) >= 4:
                break
            actions.append(item)

    return ExecutivePdfBrief(
        executive_summary=summary,
        campaign_commentary=campaign_commentary,
        sku_analysis=sku_analysis,
        risks_and_limits=risks,
        priority_actions=actions,
    )


def _maybe_enrich_brief_with_llm(
    brief: ExecutivePdfBrief,
    metrics: dict[str, Any],
    pipeline: Any | None,
) -> ExecutivePdfBrief:
    if pipeline is None or getattr(getattr(pipeline, "router", None), "mock_mode", True):
        return brief
    try:
        system_prompt = (
            "Bạn là Giám đốc Phân tích Marketing của Di Động Việt. "
            "Hãy viết tóm tắt điều hành ngắn gọn bằng tiếng Việt chuẩn doanh nghiệp dựa trên JSON số liệu đã cung cấp. "
            "Tuyệt đối không dùng Markdown (#, **, `), không bịa số liệu mới, chỉ trả về JSON hợp lệ theo schema."
        )
        user_prompt = json.dumps(
            {
                "metrics_summary": {
                    "revenue": _fmt_vnd(metrics.get("revenue")),
                    "units_sold": metrics.get("units_sold"),
                    "asp": _fmt_vnd(metrics.get("ASP")),
                    "roas_proxy": metrics.get("ROAS"),
                    "roi_proxy": metrics.get("ROI"),
                    "best_sku": (metrics.get("best_selling_product") or {}).get("name"),
                    "worst_sku": (metrics.get("worst_selling_product") or {}).get("name"),
                },
                "draft_brief": brief.model_dump(),
            },
            ensure_ascii=False,
        )
        resp = pipeline.router.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=ExecutivePdfBrief,
        )
        if getattr(resp, "parsed", None) and isinstance(resp.parsed, ExecutivePdfBrief):
            parsed = resp.parsed
            if parsed.executive_summary and parsed.campaign_commentary:
                return parsed
    except Exception:
        pass
    return brief


def build_executive_pdf(
    *,
    report_record: dict[str, Any],
    dashboard_data: dict[str, Any] | None,
    repository: Any,
    pipeline: Any | None = None,
) -> bytes:
    reg_font, bold_font = _resolve_unicode_fonts()
    dash = dashboard_data if isinstance(dashboard_data, dict) else {}
    charts = dash.get("charts") or {}
    recommendations = dash.get("recommendations") or []
    kpi_cards = dash.get("kpi_cards") or []
    last_run = dash.get("last_run") or {}
    run_id = str(report_record.get("run_id") or last_run.get("run_id") or "N/A")
    report_title = _strip_markdown_artifacts(
        str(report_record.get("user_query") or report_record.get("title") or "Báo cáo Điều hành Marketing & Kinh doanh")
    )

    snapshot = repository.load_snapshot()
    metrics = MetricsTool().compute(snapshot)
    if not charts:
        try:
            from src.core.utils.dashboard_builder import build_dashboard
            built = build_dashboard(
                run_id=run_id,
                metrics=metrics,
                agent_status=[],
                insights=[],
                recommendations=[],
                pipeline_status="COMPLETED",
                started_at=None,
                completed_at=None,
                report_path=None,
                route_trace={},
            )
            charts = built.model_dump(mode="json").get("charts") or {}
        except Exception:
            charts = {}
    brief = _maybe_enrich_brief_with_llm(_build_deterministic_brief(metrics, recommendations), metrics, pipeline)

    partial_info = _detect_partial_months(snapshot.get("sales") or [])
    partial_month_note = partial_info.get("note", "")
    channel_counts: dict[str, int] = {}
    for camp in snapshot.get("campaigns") or []:
        ch = str(camp.get("channel") or "").strip()
        if ch:
            channel_counts[ch] = channel_counts.get(ch, 0) + 1

    paid_campaigns: list[dict[str, Any]] = []
    organic_rev = 0.0
    for row in snapshot.get("campaign_sales") or []:
        cname = str(row.get("campaign_name") or "")
        rev_val = float(row.get("revenue") or 0)
        if "organic" in cname.lower() or "unattributed" in cname.lower():
            organic_rev += rev_val
        else:
            paid_campaigns.append({"campaign_name": cname, "revenue": rev_val})

    chart_images = _render_charts_png(
        charts,
        reg_font,
        partial_info=partial_info,
        channel_counts=channel_counts,
        paid_campaigns=paid_campaigns,
        organic_rev=organic_rev,
        total_rev=float(metrics.get("revenue") or 0),
    )
    archive_files: dict[str, bytes] = {
        "regular.ttf": reg_font.read_bytes(),
        "bold.ttf": bold_font.read_bytes(),
        **chart_images,
    }
    archive = fitz.Archive([(data, name) for name, data in archive_files.items()])

    created_raw = report_record.get("created_at") or last_run.get("completed_at") or datetime.now()
    if isinstance(created_raw, datetime):
        date_str = created_raw.strftime("%d/%m/%Y %H:%M")
    else:
        date_str = str(created_raw)[:16].replace("T", " ")

    score_rows = []
    if kpi_cards:
        for card in kpi_cards[:6]:
            key = str(card.get("key") or "").lower()
            tier = "Xác thực" if key in {"revenue", "units_sold"} else "Ước lượng Proxy"
            val_text = str(card.get("display_value") or "N/A")
            if key == "revenue" or key == "profit":
                val_text = _fmt_vnd(card.get("value"))
            elif key == "units_sold":
                val_text = f"{_fmt_int(card.get('value'))} máy (ASP: {_fmt_vnd(metrics.get('ASP'))})"
            elif key in {"roas", "roi"} and card.get("value") is not None:
                val_text = f"{_fmt_vi_decimal(card.get('value'), 2)}x"
            elif key == "conversion_rate" and card.get("value") is not None:
                raw_cvr = float(card.get("value"))
                pct_val = raw_cvr * 100 if raw_cvr <= 1 else raw_cvr
                val_text = f"{_fmt_vi_decimal(pct_val, 2)}%"
            score_rows.append((card.get("label") or key, val_text, tier))
    else:
        score_rows = [
            ("Doanh thu toàn chuỗi", _fmt_vnd(metrics.get("revenue")), "Xác thực"),
            ("Số lượng bán & ASP", f"{_fmt_int(metrics.get('units_sold'))} máy ({_fmt_vnd(metrics.get('ASP'))})", "Xác thực"),
            ("Doanh thu sau MKT (Chưa trừ COGS)", _fmt_vnd(metrics.get("profit")), "Ước lượng Proxy"),
            ("ROAS (Proxy)", f"{_fmt_vi_decimal(metrics.get('ROAS') or 0, 2)}x", "Ước lượng Proxy"),
            ("ROI (Proxy)", f"{_fmt_vi_decimal(metrics.get('ROI') or 0, 2)}x", "Ước lượng Proxy"),
            ("Tỷ lệ chuyển đổi / Reach", f"{_fmt_vi_decimal(float(metrics.get('conversion_rate') or 0) * 100, 2)}%", "Ước lượng Proxy"),
        ]

    top_products = list((metrics.get("product_units") or {}).items())[:5]
    channel_rows = list((metrics.get("channel_revenue") or metrics.get("channel_performance") or {}).items())[:8]

    trend_caption = "Biểu đồ 3: Xu hướng doanh thu theo từng tháng."
    if partial_month_note:
        trend_caption = f"{trend_caption} {partial_month_note}"

    chart_blocks_page2: list[str] = []
    for img_name, caption in (
        ("chart_region.png", "Biểu đồ 1: Phân bổ doanh thu theo khu vực kinh tế."),
        ("chart_channel.png", "Biểu đồ 2: ROI TB (Proxy) theo 8 kênh truyền thông (đơn vị: x, chưa khấu trừ COGS)."),
    ):
        if img_name in chart_images:
            chart_blocks_page2.append(
                f'<div class="chart-box"><img src="{img_name}" class="chart-img" />'
                f'<p class="caption">{_esc(caption)}</p></div>'
            )

    chart_blocks_page3: list[str] = []
    for img_name, caption in (
        ("chart_trend.png", trend_caption),
        ("chart_campaigns.png", "Biểu đồ 4: Top chiến dịch trả phí đóng góp doanh thu cao nhất (đã tách Organic)."),
    ):
        if img_name in chart_images:
            chart_blocks_page3.append(
                f'<div class="chart-box"><img src="{img_name}" class="chart-img" />'
                f'<p class="caption">{_esc(caption)}</p></div>'
            )

    chart_section_html = "".join(chart_blocks_page2)
    if chart_blocks_page3:
        chart_section_html += '<div style="page-break-before: always;"></div>' + "".join(chart_blocks_page3)

    html_doc = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<style>
@font-face {{
  font-family: "ReportSans";
  src: url("regular.ttf");
  font-weight: normal;
}}
@font-face {{
  font-family: "ReportSans";
  src: url("bold.ttf");
  font-weight: bold;
}}
body {{
  font-family: "ReportSans", sans-serif;
  font-size: 9.5pt;
  line-height: 1.48;
  color: #0F172A;
}}
.brand-bar {{
  border-bottom: 2px solid #2563EB;
  padding-bottom: 8px;
  margin-bottom: 12px;
}}
.brand-kicker {{
  font-size: 8pt;
  font-weight: bold;
  color: #2563EB;
  letter-spacing: 0.6px;
  text-transform: uppercase;
  margin: 0 0 3px 0;
}}
h1 {{
  font-size: 15pt;
  font-weight: bold;
  color: #0F172A;
  margin: 0 0 4px 0;
}}
.meta {{
  font-size: 8.5pt;
  color: #475569;
  margin: 0;
}}
h2 {{
  font-size: 11pt;
  font-weight: bold;
  color: #1E3A8A;
  border-bottom: 1px solid #CBD5E1;
  padding-bottom: 3px;
  margin: 14px 0 7px 0;
}}
p {{
  margin: 0 0 6px 0;
  color: #1E293B;
}}
ul {{
  margin: 0 0 8px 0;
  padding-left: 16px;
}}
li {{
  margin-bottom: 3px;
  color: #1E293B;
}}
table {{
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  margin: 6px 0 8px 0;
  font-size: 8.3pt;
}}
th {{
  color: #0F172A;
  font-weight: bold;
  text-align: left;
  padding: 4px 6px;
  border-top: 1.5px solid #1E3A8A;
  border-bottom: 1.2px solid #94A3B8;
}}
td {{
  padding: 4px 6px;
  border-bottom: 1px solid #E2E8F0;
  color: #334155;
  vertical-align: top;
}}
.table-compact th, .table-compact td {{
  padding: 3px 6px;
  font-size: 8.1pt;
}}
.table-note {{
  font-size: 7.6pt;
  color: #64748B;
  font-style: italic;
  margin: -3px 0 6px 0;
}}
.chart-box {{
  margin: 4px 0 6px 0;
  text-align: center;
  padding: 0;
  break-inside: avoid;
  page-break-inside: avoid;
}}
.chart-img {{
  width: 100%;
}}
.caption {{
  font-size: 7.8pt;
  color: #64748B;
  margin: 2px 0 0 0;
}}
.appendix {{
  margin-top: 14px;
  padding: 8px 10px;
  border: 1px solid #CBD5E1;
  border-left: 3px solid #2563EB;
  font-size: 8pt;
  color: #475569;
}}
</style>
</head>
<body>
  <div class="brand-bar">
    <p class="brand-kicker">DI ĐỘNG VIỆT RETAIL • BÁO CÁO ĐIỀU HÀNH MARKETING &amp; KINH DOANH</p>
    <h1>{_esc(report_title)}</h1>
    <p class="meta">Ngày xuất: {_esc(date_str)} • Chu kỳ dữ liệu: 2 năm (07/2024–07/2026)</p>
  </div>

  <h2>1. Bảng điểm KPI Tổng quan</h2>
  <table>
    <thead>
      <tr>
        <th style="width: 38%;">Chỉ số</th>
        <th style="width: 42%;">Giá trị</th>
        <th style="width: 20%;">Phân loại</th>
      </tr>
    </thead>
    <tbody>
      {"".join(f"<tr><td><b>{_esc(lbl)}</b></td><td>{_esc(val)}</td><td>{_esc(tier)}</td></tr>" for lbl, val, tier in score_rows)}
    </tbody>
  </table>

  <h2>2. Tóm tắt Điều hành</h2>
  <ul>
    {"".join(f"<li>{_esc(item)}</li>" for item in brief.executive_summary)}
  </ul>

  <h2>3. Phân tích Chiến dịch &amp; Danh mục Sản phẩm</h2>
  <p>{_esc(brief.campaign_commentary)}</p>
  <p>{_esc(brief.sku_analysis)}</p>

  <table>
    <thead>
      <tr>
        <th style="width: 55%;">Top SKU theo sản lượng</th>
        <th style="width: 45%;">Sản lượng bán</th>
      </tr>
    </thead>
    <tbody>
      {"".join(f"<tr><td>{_esc(name)}</td><td>{_esc(_fmt_int(qty))} máy</td></tr>" for name, qty in top_products)}
    </tbody>
  </table>

  <div style="page-break-before: always;"></div>

  <h2>4. Hiệu quả theo Kênh truyền thông</h2>
  <table class="table-compact">
    <thead>
      <tr>
        <th style="width: 30%;">Kênh truyền thông</th>
        <th style="width: 25%;">Chuyển đổi</th>
        <th style="width: 25%;">Độ phủ (Reach)</th>
        <th style="width: 20%;">ROI TB (Proxy)</th>
      </tr>
    </thead>
    <tbody>
      {"".join(f"<tr><td>{_esc(ch)}</td><td>{_esc(_fmt_int(vals.get('conversions')))}</td><td>{_esc(_fmt_int(vals.get('reach')))}</td><td>{_fmt_vi_decimal(vals.get('avg_roi', 0) or 0, 2)}x</td></tr>" for ch, vals in channel_rows)}
    </tbody>
  </table>
  <p class="table-note">Ghi chú: ROI TB (Proxy) là trung bình cộng ROI (Proxy) của các chiến dịch thuộc kênh (không tính trọng số ngân sách), nên kênh quy mô nhỏ có tỷ suất cao (như Instagram) có thể hiển thị ROI trung bình cao hơn kênh quy mô lớn (như YouTube).</p>

  <h2>5. Trực quan hóa Hiệu suất</h2>
  {chart_section_html}
  <div style="page-break-before: always;"></div>

  <h2>6. Kế hoạch Hành động Ưu tiên</h2>
  <table>
    <thead>
      <tr>
        <th style="width: 36%;">Hành động đề xuất</th>
        <th style="width: 20%;">Phụ trách / Kênh</th>
        <th style="width: 23%;">Chỉ tiêu tham chiếu</th>
        <th style="width: 21%;">Ghi chú</th>
      </tr>
    </thead>
    <tbody>
      {"".join(f'<tr><td>{_esc(act.action)}</td><td>{_esc(act.owner)}</td><td>{_esc(act.target_kpi)}</td><td style="white-space: nowrap;">{_esc(act.timeline)}</td></tr>' for act in brief.priority_actions)}
    </tbody>
  </table>

  <h2>7. Rủi ro &amp; Giới hạn Dữ liệu</h2>
  <ul>
    {"".join(f"<li>{_esc(r)}</li>" for r in brief.risks_and_limits)}
  </ul>

  <div class="appendix">
    <b>Phụ lục: Phạm vi Dữ liệu &amp; Phương pháp</b><br/>
    • Mã phiên tham chiếu: #{_esc(run_id)}<br/>
    • Bảng SQL nguồn: sales, marketing_campaigns, social_sentiment, competitor_products, sales_performance (SQLite).<br/>
    • Phân loại độ tin cậy: Chỉ số <b>Xác thực</b> được tính trực tiếp từ giao dịch; chỉ số <b>Ước lượng Proxy</b> sử dụng phân bổ đơn chạm và chưa trừ giá vốn COGS (~88–92%); các chỉ số AOV, CTR, CPC không hiển thị do schema thiếu cột order_id, clicks, impressions.
  </div>
</body>
</html>"""

    buf = io.BytesIO()
    story = fitz.Story(html=html_doc, archive=archive)
    writer = fitz.DocumentWriter(buf)
    mediabox = fitz.paper_rect("a4")
    where = fitz.Rect(40, 52, mediabox.width - 40, mediabox.height - 46)

    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev, None)
        writer.end_page()
    writer.close()

    doc = fitz.open(stream=buf.getvalue(), filetype="pdf")
    total_pages = len(doc)
    stamp_font = fitz.Font(fontfile=str(reg_font))
    for i, page in enumerate(doc):
        if i > 0:
            page.insert_text(
                fitz.Point(40, 34),
                "Di Động Việt Retail — Báo cáo Điều hành Marketing & Kinh doanh",
                fontsize=8,
                fontname="ReportStamp",
                fontfile=str(reg_font),
                color=(0.39, 0.45, 0.55),
            )
            page.draw_line(fitz.Point(40, 39), fitz.Point(mediabox.width - 40, 39), color=(0.82, 0.85, 0.9), width=0.6)

        footer_y = mediabox.height - 26
        page.draw_line(
            fitz.Point(40, footer_y - 9),
            fitz.Point(mediabox.width - 40, footer_y - 9),
            color=(0.82, 0.85, 0.9),
            width=0.6,
        )
        page.insert_text(
            fitz.Point(40, footer_y),
            "Di Động Việt Retail • Tài liệu điều hành nội bộ",
            fontsize=8,
            fontname="ReportStamp",
            fontfile=str(reg_font),
            color=(0.39, 0.45, 0.55),
        )
        page_label = f"Trang {i + 1} / {total_pages}"
        text_w = stamp_font.text_length(page_label, fontsize=8)
        page.insert_text(
            fitz.Point(mediabox.width - 40 - text_w, footer_y),
            page_label,
            fontsize=8,
            fontname="ReportStamp",
            fontfile=str(reg_font),
            color=(0.39, 0.45, 0.55),
        )

    out_bytes = doc.tobytes(deflate=True)
    doc.close()
    return out_bytes
