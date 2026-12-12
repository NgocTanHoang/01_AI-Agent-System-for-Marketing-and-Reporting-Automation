from typing import Any

def get_insight_synthesizer_fallback(metrics: dict[str, Any]) -> str:
    """Generate deterministic fallback text for the Insight Synthesizer Agent."""
    return (
        f"- {metrics['best_selling_product']['name']} is the clearest current growth lever in the portfolio.\n"
        "- Budget should migrate progressively toward the best-performing channel before increasing total spend.\n"
        "- External demand framing around AI and camera value should only be amplified where supporting evidence is present."
    )
