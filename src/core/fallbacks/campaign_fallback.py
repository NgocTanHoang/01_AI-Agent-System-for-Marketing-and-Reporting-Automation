from typing import Any

def get_campaign_performance_fallback(metrics: dict[str, Any]) -> str:
    """Generate deterministic fallback text for the Campaign Performance Agent."""
    best = metrics.get("best_campaign") or {}
    worst = metrics.get("worst_campaign") or {}
    return (
        f"- {best.get('campaign_name', 'No campaign available')} leads current efficiency with a success score of {best.get('campaign_success_score', 0)} and ROI (proxy) of {best.get('roi', 0)}.\n"
        f"- {worst.get('campaign_name', 'No campaign available')} is the weakest current campaign and should be reviewed for spending discipline.\n"
        "- Budget should shift toward the stronger converting channel before any top-line expansion in total spend."
    )
