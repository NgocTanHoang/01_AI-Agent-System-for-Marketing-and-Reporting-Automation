from typing import Any

def get_market_research_fallback(search_results: list[dict[str, Any]]) -> str:
    """Generate deterministic fallback text for the Market Research Agent."""
    if search_results:
        return (
            "- AI-led productivity messaging and differentiated camera experience remain visible themes in recent external signals.\n"
            "- Premium positioning is still viable when feature value is demonstrated with credible proof rather than generic claims.\n"
            "- Competitive pressure remains high, so message clarity and creative quality still matter as much as feature breadth."
        )
    else:
        return (
            "- No live external market search results were available in this run.\n"
            "- Because outside evidence is limited, budget changes should stay anchored to deterministic internal KPI performance.\n"
            "- Re-run market retrieval when live search is stable if external trend validation is required."
        )
