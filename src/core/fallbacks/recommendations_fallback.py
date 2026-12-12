from typing import Any
from src.core.schemas import Recommendation

def get_recommendations_fallback(metrics: dict[str, Any]) -> list[Recommendation]:
    """Generate deterministic recommendations fallback list."""
    best_campaign = metrics.get("best_campaign") or {}
    return [
        Recommendation(
            campaign_name="AI Growth Sprint",
            target_audience="High-intent Millennials and premium-adjacent Gen Z segments",
            product_focus=metrics["best_selling_product"]["name"],
            channel=best_campaign.get("channel", "TikTok"),
            budget_suggestion=f"Reallocate 15-20% of budget into {best_campaign.get('channel', 'the strongest current ROI channel')}",
            kpi_target=f"ROAS > {max((metrics['ROAS'] or 0) * 1.1, 1):.2f}x and conversion rate > {max((metrics['conversion_rate'] or 0) * 1.05, 0):.2%}",
            expected_impact="Improves revenue concentration behind the strongest SKU and may lift allocated revenue by roughly 8-12% if channel efficiency holds.",
            rationale="The best-selling SKU already shows proven demand, so budget should amplify an asset that is already demonstrating pull.",
            risk="If inventory depth or creative saturation is already constrained, incremental budget may hit diminishing returns quickly.",
            confidence_level="Medium-high",
            action_items=[
                "Refresh creative around AI value and product proof points.",
                "Shift budget in weekly increments instead of a single aggressive move.",
                "Check inventory coverage before scaling the winning channel.",
            ],
        ),
        Recommendation(
            campaign_name="Recovery Sprint",
            target_audience="Price-sensitive audiences in underperforming segments",
            product_focus=metrics["worst_selling_product"]["name"],
            channel="Meta with search-aligned retargeting",
            budget_suggestion="Use a tightly scoped test budget with bundle or installment offers",
            kpi_target="Increase unit sales by at least 15% without allowing CPA to exceed the current blended threshold",
            expected_impact="Quickly tests whether the weakest SKU can recover through offer and messaging changes before larger spend commitments.",
            rationale="The weakest SKU needs a controlled test rather than broad budget support, so the team can isolate whether the issue sits in offer, message, or audience fit.",
            risk="If product-market fit is structurally weak, even a controlled test may not restore demand efficiently.",
            confidence_level="Medium",
            action_items=[
                "Launch a controlled bundle or installment test for the weakest SKU.",
                "Compare conversion by audience segment before expanding spend.",
                "Stop the test early if CPA exceeds the current blended threshold.",
            ],
        ),
        Recommendation(
            campaign_name="Retention Loop",
            target_audience="High-intent visitors and near-upgrade customer cohorts",
            product_focus=metrics["best_selling_product"]["name"],
            channel="CRM with paid retargeting",
            budget_suggestion="Reserve 8-12% of budget for retargeting and CRM conversion support",
            kpi_target=f"Lift conversion rate to at least {max((metrics['conversion_rate'] or 0) * 1.08, 0):.2%} while keeping blended ROAS above {max((metrics['ROAS'] or 0) * 0.95, 1):.2f}x",
            expected_impact="Captures existing warm demand more efficiently before additional cold-acquisition expansion is required.",
            rationale="The leading SKU is already moving well, so retention and remarketing can monetize warm demand more efficiently than incremental cold spend.",
            risk="If the warm audience pool is already small or saturated, the incremental conversion gain may plateau quickly.",
            confidence_level="Medium-high",
            action_items=[
                "Build a 7-day retargeting audience for visits to the lead SKU.",
                "Pair retargeting with urgency or trade-in messaging.",
                "Measure assisted conversions separately from prospecting.",
            ],
        ),
    ]
