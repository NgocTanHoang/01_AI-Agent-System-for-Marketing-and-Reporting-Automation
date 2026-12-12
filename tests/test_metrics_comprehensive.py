from __future__ import annotations

import math

from src.core.fallbacks.analyst_fallback import get_data_analyst_fallback
from src.core.metrics import MetricsTool


def _assert_no_nan_or_inf(obj):
    if isinstance(obj, float):
        assert not math.isnan(obj) and not math.isinf(obj)
    elif isinstance(obj, dict):
        for val in obj.values():
            _assert_no_nan_or_inf(val)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_nan_or_inf(item)


def test_metrics_known_fixture_exact_values():
    snapshot = {
        "sales": [
            {"model_name": "Phone A", "units_sold": 10, "unit_price": 100.0},
            {"model_name": "Phone B", "units_sold": 5, "unit_price": 200.0},
        ],
        "campaigns": [
            {"campaign_name": "Camp 1", "channel": "TikTok", "budget": 400.0, "reach": 2000, "conversions": 40, "roi": 3.0},
            {"campaign_name": "Camp 2", "channel": "Meta", "budget": 100.0, "reach": 500, "conversions": 10, "roi": 1.0},
        ],
        "campaign_sales": [
            {"campaign_name": "Camp 1", "channel": "TikTok", "revenue": 1500.0, "units_sold": 12},
            {"campaign_name": "Camp 2", "channel": "Meta", "revenue": 500.0, "units_sold": 3},
        ],
        "performance": [
            {"month_period": "2026-01", "model_name": "Phone A", "units_sold": 10, "revenue": 1000.0},
            {"month_period": "2026-02", "model_name": "Phone B", "units_sold": 5, "revenue": 1000.0},
        ],
    }

    m = MetricsTool().compute(snapshot)
    _assert_no_nan_or_inf(m)

    assert m["revenue"] == 2000.0
    assert m["units_sold"] == 15
    assert m["ASP"] == 2000.0 / 15
    assert m["AOV"] is None
    assert "AOV" in m["unavailable_metrics"]
    assert "true_profit" in m["unavailable_metrics"]
    assert "true_roi" in m["unavailable_metrics"]
    assert m["revenue_minus_budget_proxy"] == 1500.0
    assert m["attributed_revenue_to_budget_ratio"] == 4.0
    assert m["revenue_to_budget_return_proxy"] == 3.0
    assert m["budget_per_conversion"] == 500.0 / 50
    assert m["conversion_to_reach_ratio"] == 50 / 2500
    assert m["total_marketing_spend"] == 500.0
    assert m["profit"] == 1500.0
    assert m["ROAS"] == 4.0
    assert m["ROI"] == 3.0
    assert m["conversion_rate"] == 50 / 2500
    assert m["CPA/CAC"] == 500.0 / 50
    assert m["best_selling_product"] == {"name": "Phone A", "units_sold": 10}
    assert m["worst_selling_product"] == {"name": "Phone B", "units_sold": 5}
    assert m["best_campaign"]["campaign_name"] == "Camp 1"
    assert m["worst_campaign"]["campaign_name"] == "Camp 2"
    assert m["CTR"] is None
    assert m["CPC"] is None
    assert "CTR" in m["unavailable_metrics"]
    assert "CPC" in m["unavailable_metrics"]


def test_metrics_handles_empty_zero_null_and_negative_roi():
    empty_metrics = MetricsTool().compute({"sales": [], "campaigns": [], "campaign_sales": [], "performance": []})
    _assert_no_nan_or_inf(empty_metrics)
    assert empty_metrics["revenue"] == 0.0
    assert empty_metrics["ROAS"] is None
    assert empty_metrics["ROI"] is None
    assert empty_metrics["conversion_rate"] is None
    assert empty_metrics["CPA/CAC"] is None
    assert empty_metrics["ASP"] is None
    assert empty_metrics["AOV"] is None
    assert "N/A" in get_data_analyst_fallback(empty_metrics)

    edge_snapshot = {
        "sales": [{"model_name": None, "units_sold": None, "unit_price": float("nan")}],
        "campaigns": [
            {"campaign_name": "ZeroCamp", "channel": "TikTok", "budget": 0, "reach": 0, "conversions": 0, "roi": -2.5},
        ],
        "campaign_sales": [],
        "performance": [{"month_period": None, "model_name": None, "units_sold": 0, "revenue": None}],
    }
    edge_metrics = MetricsTool().compute(edge_snapshot)
    _assert_no_nan_or_inf(edge_metrics)
    assert edge_metrics["ROAS"] is None
    assert edge_metrics["campaign_success_score"]["top_campaigns"][0]["campaign_success_score"] == 0.0
