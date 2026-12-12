from typing import Any

def get_creative_researcher_fallback(search_results: list[dict[str, Any]]) -> str:
    """Generate deterministic fallback text for the Creative Researcher Agent."""
    if search_results:
        return (
            "### Competitive Intelligence\n"
            "- TikTok content hooks focusing on trade-in and upgrade value show higher organic reach metrics.\n"
            "- Competitor campaigns highlight flexible installment plans as a primary acquisition driver for new smartphone flagships.\n\n"
            "### Creative Hooks for Short-Form Content\n"
            "- Hook 1: 'Your old phone is worth more than you think' - trade-in value reveal format for TikTok.\n"
            "- Hook 2: 'Camera quality test: flagship vs mid-range' - side-by-side comparison Reel.\n\n"
            "### Concept Proposals\n"
            "- Concept: AI Camera Challenge | Target: Gen Z creators | Key Message: Practical AI in daily life | Differentiator: Real user scenarios over spec sheets."
        )
    else:
        return (
            "### Competitive Intelligence\n"
            "- No live external market search results were available in this run. Internal metrics are the sole basis.\n\n"
            "### Creative Hooks for Short-Form Content\n"
            "- Hook 1: 'Why this phone outsells everything else at Di Dong Viet' - internal bestseller reveal.\n"
            "- Hook 2: 'Trade-in in 60 seconds' - process simplicity demonstration.\n\n"
            "### Concept Proposals\n"
            "- Concept: Bestseller Spotlight | Target: Upgrade-ready millennials | Key Message: Proven demand | Differentiator: Backed by real sales data."
        )
