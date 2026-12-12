from typing import Any

def get_product_strategy_fallback(metrics: dict[str, Any]) -> str:
    """Generate deterministic fallback text for the Product Strategy Agent."""
    return (
        f"- Prioritize {metrics['best_selling_product']['name']} as the lead product for the next growth cycle.\n"
        f"- Rework demand for {metrics['worst_selling_product']['name']} through pricing, bundling, or landing-page testing before further scale.\n"
        "- Keep portfolio focus on the products already driving revenue before expanding into lower-confidence SKUs."
    )
