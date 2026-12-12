from __future__ import annotations

import math
from collections import defaultdict
from statistics import mean
from typing import Any


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return default if (math.isnan(num) or math.isinf(num)) else num


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(num) or math.isinf(num):
        return default
    return int(num)


class MetricsTool:
    _METRIC_KEY_MAP = {
        "metric.revenue": "revenue",
        "metric.units_sold": "units_sold",
        "metric.asp": "ASP",
        "metric.aov": "AOV",
        "metric.roas_proxy": "attributed_revenue_to_budget_ratio",
        "metric.revenue_minus_budget_proxy": "revenue_minus_budget_proxy",
        "metric.revenue_to_budget_return_proxy": "revenue_to_budget_return_proxy",
        "metric.budget_per_conversion": "budget_per_conversion",
        "metric.conversion_to_reach_ratio": "conversion_to_reach_ratio",
        "metric.ctr": "CTR",
        "metric.cpc": "CPC",
    }
    _UNAVAILABLE_KEY_MAP = {
        "metric.ctr": "CTR",
        "metric.cpc": "CPC",
        "metric.aov": "AOV",
        "metric.true_profit": "true_profit",
        "metric.true_roi": "true_roi",
        "metric.actual_cpa": "actual_cpa",
    }

    def __init__(self, knowledge_layer: Any | None = None) -> None:
        self._knowledge_layer = knowledge_layer

    def _get_knowledge_layer(self) -> Any | None:
        if self._knowledge_layer is None:
            try:
                from src.core.knowledge import MarketingDomainIntelligenceLayer

                self._knowledge_layer = MarketingDomainIntelligenceLayer()
            except Exception:
                return None
        return self._knowledge_layer

    def _build_registry_metadata(self) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
        layer = self._get_knowledge_layer()
        if layer is None:
            return {}, {}

        definitions: dict[str, dict[str, str]] = {}
        unavailable: dict[str, str] = {}
        for metric_item in layer.list_metrics():
            mapped_key = self._METRIC_KEY_MAP.get(metric_item.knowledge_id)
            if mapped_key:
                formula_expr = metric_item.definition
                if metric_item.formula_id:
                    formula_item = layer.get_formula(metric_item.formula_id)
                    if formula_item is not None:
                        formula_expr = formula_item.expression
                definitions[mapped_key] = {
                    "status": metric_item.data_availability.value,
                    "formula": formula_expr,
                    "grain": metric_item.calculation_grain,
                    "knowledge_id": metric_item.knowledge_id,
                }
            unavail_key = self._UNAVAILABLE_KEY_MAP.get(metric_item.knowledge_id)
            if unavail_key and metric_item.data_availability.value == "UNSUPPORTED":
                reason = metric_item.limitations[0] if metric_item.limitations else metric_item.description
                unavailable[unavail_key] = reason
        return definitions, unavailable

    def compute(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        sales = snapshot.get("sales") or []
        campaigns = snapshot.get("campaigns") or []
        campaign_sales = snapshot.get("campaign_sales") or []
        performance = snapshot.get("performance") or []

        total_revenue = float(sum(_safe_int(row.get("units_sold")) * _safe_float(row.get("unit_price")) for row in sales))
        has_campaign_col = any("campaign_id" in row for row in sales)
        if has_campaign_col:
            attributed_revenue = float(
                sum(
                    _safe_int(row.get("units_sold")) * _safe_float(row.get("unit_price"))
                    for row in sales
                    if row.get("campaign_id") is not None
                )
            )
        else:
            attributed_revenue = total_revenue
        organic_revenue = max(0.0, total_revenue - attributed_revenue)
        total_units = int(sum(_safe_int(row.get("units_sold")) for row in sales))
        total_spend = float(sum(_safe_float(row.get("budget")) for row in campaigns))
        total_conversions = int(sum(_safe_int(row.get("conversions")) for row in campaigns))
        total_reach = int(sum(_safe_int(row.get("reach")) for row in campaigns))
        transactions = len(sales)
        profit_proxy = total_revenue - total_spend
        roas_proxy = (attributed_revenue / total_spend) if total_spend > 0 else None
        roi_proxy = ((attributed_revenue - total_spend) / total_spend) if total_spend > 0 else None
        conversion_to_reach = (total_conversions / total_reach) if total_reach > 0 else None
        budget_per_conversion = (total_spend / total_conversions) if total_conversions > 0 else None
        asp = (total_revenue / total_units) if total_units > 0 else None
        aov = None  # UNSUPPORTED: order_id absent; sales rows are multi-unit batches

        product_units: dict[str, int] = defaultdict(int)
        product_revenue: dict[str, float] = defaultdict(float)
        region_revenue: dict[str, float] = defaultdict(float)
        region_units: dict[str, int] = defaultdict(int)
        for row in sales:
            model_name = row.get("model_name") or "Unknown"
            region_name = row.get("region") or "Unknown"
            units = _safe_int(row.get("units_sold"))
            price = _safe_float(row.get("unit_price"))
            rev = units * price
            product_units[model_name] += units
            product_revenue[model_name] += rev
            region_units[region_name] += units
            region_revenue[region_name] += rev

        best_product = max(product_units.items(), key=lambda item: item[1]) if product_units else ("N/A", 0)
        worst_product = min(product_units.items(), key=lambda item: item[1]) if product_units else ("N/A", 0)

        max_roi = max((_safe_float(row.get("roi")) for row in campaigns if _safe_float(row.get("roi")) > 0), default=0.0) or 1.0
        max_conversions = max((_safe_int(row.get("conversions")) for row in campaigns if _safe_int(row.get("conversions")) > 0), default=0) or 1
        max_reach = max((_safe_int(row.get("reach")) for row in campaigns if _safe_int(row.get("reach")) > 0), default=0) or 1

        scored_campaigns = []
        for row in campaigns:
            roi_val = max(_safe_float(row.get("roi")), 0.0)
            conv_val = max(_safe_int(row.get("conversions")), 0)
            reach_val = max(_safe_int(row.get("reach")), 0)
            score = round(
                (
                    (roi_val / max_roi) * 0.5
                    + (conv_val / max_conversions) * 0.3
                    + (reach_val / max_reach) * 0.2
                )
                * 100,
                1,
            )
            scored_campaigns.append(
                {
                    **row,
                    "roi": _safe_float(row.get("roi")),
                    "conversions": conv_val,
                    "reach": reach_val,
                    "budget": _safe_float(row.get("budget")),
                    "campaign_success_score": score,
                }
            )

        best_campaign = max(scored_campaigns, key=lambda item: item["campaign_success_score"]) if scored_campaigns else None
        worst_campaign = min(scored_campaigns, key=lambda item: item["campaign_success_score"]) if scored_campaigns else None

        monthly_revenue: dict[str, float] = defaultdict(float)
        for row in performance:
            period = row.get("month_period") or "Unknown"
            monthly_revenue[period] += _safe_float(row.get("revenue"))

        channel_summary: dict[str, dict[str, float]] = {}
        for row in scored_campaigns:
            ch = str(row.get("channel") or "Unknown")
            if ch not in channel_summary:
                channel_summary[ch] = {"budget": 0.0, "conversions": 0.0, "reach": 0.0, "roi_sum": 0.0, "count": 0.0}
            channel_summary[ch]["budget"] += _safe_float(row.get("budget"))
            channel_summary[ch]["conversions"] += float(_safe_int(row.get("conversions")))
            channel_summary[ch]["reach"] += float(_safe_int(row.get("reach")))
            channel_summary[ch]["roi_sum"] += _safe_float(row.get("roi"))
            channel_summary[ch]["count"] += 1.0
        channel_revenue: dict[str, dict[str, float]] = {
            ch: {
                "budget": round(vals["budget"], 2),
                "conversions": int(vals["conversions"]),
                "reach": int(vals["reach"]),
                "avg_roi": round(vals["roi_sum"] / vals["count"], 2) if vals["count"] > 0 else 0.0,
            }
            for ch, vals in sorted(channel_summary.items(), key=lambda item: item[1]["conversions"], reverse=True)
        }

        product_focus_recommendation = (
            f"Scale {best_product[0]} as the hero SKU and remediate {worst_product[0]} with channel-specific pricing or bundling."
            if best_product[0] != "N/A"
            else "No product recommendation is available because sales data is missing."
        )

        registry_definitions, registry_unavailable = self._build_registry_metadata()

        unavailable = registry_unavailable or {
            "CTR": "CTR requires click/impression data, which is not present in the current schema.",
            "CPC": "CPC requires click data, which is not present in the current schema.",
            "AOV": "AOV requires total_revenue / number_of_orders (order_id is absent; sales rows are multi-unit batches).",
            "true_profit": "Verified profit requires COGS and operating cost fields, which are absent from the schema.",
            "true_roi": "Verified financial ROI requires COGS and audited actual spend, which are absent from the schema.",
            "actual_cpa": "Verified CPA/CAC requires audited actual ad spend and customer_id, which are absent from the schema.",
        }

        metric_definitions = registry_definitions or {
            "revenue": {"status": "SUPPORTED", "formula": "SUM(units_sold * unit_price)", "grain": "portfolio"},
            "units_sold": {"status": "SUPPORTED", "formula": "SUM(units_sold)", "grain": "portfolio"},
            "ASP": {"status": "SUPPORTED", "formula": "revenue / units_sold", "grain": "portfolio_or_sku"},
            "AOV": {"status": "UNSUPPORTED", "formula": "total_revenue / number_of_orders", "grain": "order"},
            "attributed_revenue_to_budget_ratio": {"status": "PARTIALLY_SUPPORTED", "formula": "revenue / budget", "grain": "portfolio_or_campaign"},
            "revenue_minus_budget_proxy": {"status": "PARTIALLY_SUPPORTED", "formula": "revenue - budget", "grain": "portfolio"},
            "revenue_to_budget_return_proxy": {"status": "PARTIALLY_SUPPORTED", "formula": "(revenue - budget) / budget", "grain": "portfolio"},
            "budget_per_conversion": {"status": "PARTIALLY_SUPPORTED", "formula": "budget / conversions", "grain": "campaign_or_portfolio"},
            "conversion_to_reach_ratio": {"status": "PARTIALLY_SUPPORTED", "formula": "conversions / reach", "grain": "campaign_or_portfolio"},
            "CTR": {"status": "UNSUPPORTED", "formula": "clicks / impressions", "grain": "campaign_or_ad"},
            "CPC": {"status": "UNSUPPORTED", "formula": "actual_spend / clicks", "grain": "campaign_or_ad"},
        }

        return {
            "revenue": total_revenue,
            "attributed_revenue": attributed_revenue,
            "organic_revenue": organic_revenue,
            "units_sold": total_units,
            "ASP": asp,
            "AOV": aov,
            "revenue_minus_budget_proxy": profit_proxy,
            "revenue_to_budget_return_proxy": roi_proxy,
            "attributed_revenue_to_budget_ratio": roas_proxy,
            "budget_per_conversion": budget_per_conversion,
            "conversion_to_reach_ratio": conversion_to_reach,
            # Backward-compatible aliases (qualified in metric_definitions & UI)
            "profit": profit_proxy,
            "conversion_rate": conversion_to_reach,
            "CTR": None,
            "CPC": None,
            "CPA/CAC": budget_per_conversion,
            "ROAS": roas_proxy,
            "ROI": roi_proxy,
            "metric_definitions": metric_definitions,
            "best_selling_product": {"name": best_product[0], "units_sold": best_product[1]},
            "worst_selling_product": {"name": worst_product[0], "units_sold": worst_product[1]},
            "best_campaign": best_campaign,
            "worst_campaign": worst_campaign,
            "product_focus_recommendation": product_focus_recommendation,
            "campaign_success_score": {
                "average": round(mean([row["campaign_success_score"] for row in scored_campaigns]), 1) if scored_campaigns else 0,
                "top_campaigns": scored_campaigns,
            },
            "total_marketing_spend": total_spend,
            "transactions": transactions,
            "monthly_revenue": dict(monthly_revenue),
            "product_units": dict(sorted(product_units.items(), key=lambda item: item[1], reverse=True)),
            "product_revenue": dict(sorted(product_revenue.items(), key=lambda item: item[1], reverse=True)),
            "region_revenue": dict(sorted(region_revenue.items(), key=lambda item: item[1], reverse=True)),
            "region_units": dict(sorted(region_units.items(), key=lambda item: item[1], reverse=True)),
            "channel_revenue": channel_revenue,
            "campaign_sales": campaign_sales,
            "unavailable_metrics": unavailable,
        }

