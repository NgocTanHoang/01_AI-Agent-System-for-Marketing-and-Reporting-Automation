from typing import Any

def get_data_analyst_fallback(metrics: dict[str, Any]) -> str:
    """Generate deterministic fallback text for the Data Analyst Agent."""
    roas_str = f"{metrics['ROAS']:.2f}x" if metrics.get("ROAS") is not None else "N/A"
    roi_str = f"{metrics['ROI']:.2f}x" if metrics.get("ROI") is not None else "N/A"
    asp_str = f"{metrics['ASP']:,.0f} VND" if metrics.get("ASP") is not None else "N/A"
    return (
        f"- Revenue reached {metrics['revenue']:,.0f} VND from {metrics['units_sold']:,} units sold (ASP: {asp_str}; AOV unavailable without order_id).\n"
        f"- Current ROAS (proxy) is {roas_str} and ROI (proxy, excluding COGS) is {roi_str} against the recorded marketing budget.\n"
        f"- {metrics['best_selling_product']['name']} leads volume while {metrics['worst_selling_product']['name']} is the clearest product underperformance risk."
    )
