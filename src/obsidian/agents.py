from __future__ import annotations

from typing import Any

from src.obsidian.llm import LLMResponse, ModelRouterTool
from src.obsidian.schemas import Recommendation


class ObsidianAgents:
    AGENT_SEQUENCE = [
        "Data Analyst Agent",
        "Market Research Agent",
        "Campaign Performance Agent",
        "Product Strategy Agent",
        "Insight Synthesizer Agent",
        "Report Writer Agent",
    ]

    def __init__(self, router: ModelRouterTool) -> None:
        self.router = router

    def _complete(self, agent_name: str, system_prompt: str, user_prompt: str, fallback: str) -> LLMResponse:
        return self.router.complete(
            agent_name=agent_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            fallback_builder=lambda: fallback,
        )

    def run_data_analyst(self, metrics: dict[str, Any]) -> LLMResponse:
        fallback = (
            f"- Revenue reached {metrics['revenue']:,.0f} VND across {metrics['units_sold']:,} units.\n"
            f"- ROAS is {metrics['ROAS']:.2f}x and ROI is {metrics['ROI']:.2f}x on the current marketing spend.\n"
            f"- {metrics['best_selling_product']['name']} leads volume while {metrics['worst_selling_product']['name']} is the weakest SKU."
        )
        return self._complete(
            "Data Analyst Agent",
            "You explain deterministic KPI outputs for a marketing leadership audience. Respond in English only, preserve numeric values exactly, and never convert VND to USD or any other currency. Do not invent missing metrics. Return exactly 3 bullet points and keep each bullet under 24 words.",
            f"Summarize these KPI outputs in exactly 3 short bullet points. Keep currency labels in VND exactly as provided: {metrics}",
            fallback,
        )

    def run_market_research(self, topic: str, search_results: list[dict[str, Any]]) -> LLMResponse:
        if search_results:
            references = "\n".join(
                f"- {item['title']} | {item['url']} | {item['snippet']} | {item['retrieved_at']}"
                for item in search_results[:5]
            )
            fallback = (
                "- AI-led differentiation is becoming a standard smartphone message theme in 2026.\n"
                "- Premium positioning is still viable where camera and productivity features are tangible.\n"
                "- Competitive pressure remains high, so messaging quality matters as much as feature breadth."
            )
        else:
            references = "No DDGS search results were available."
            fallback = (
                "- No live DDGS results were available in this run.\n"
                "- External market validation is therefore limited.\n"
                "- Use internal KPI momentum and rerun with DDGS enabled before major budget shifts."
            )

        return self._complete(
            "Market Research Agent",
            "You summarize market and technology search results. Respond in English only with exactly 3 bullet points. Every bullet must be grounded in the provided sources. Never invent sources and always mention if no source data exists. Keep each bullet under 28 words.",
            f"Topic: {topic}\nSearch results:\n{references}\nProvide exactly 3 concise market-signal bullets in English, and keep source facts attributable.",
            fallback,
        )

    def run_campaign_performance(self, metrics: dict[str, Any]) -> LLMResponse:
        best = metrics["best_campaign"] or {}
        worst = metrics["worst_campaign"] or {}
        fallback = (
            f"- {best.get('campaign_name', 'No campaign')} leads with success score {best.get('campaign_success_score', 0)} and ROI {best.get('roi', 0)}.\n"
            f"- {worst.get('campaign_name', 'No campaign')} is weakest and needs tighter spend control.\n"
            "- Reallocate budget toward higher-conversion channels before increasing total spend."
        )
        return self._complete(
            "Campaign Performance Agent",
            "You evaluate marketing campaign performance using deterministic ROI, ROAS, conversion, and cost metrics. Respond in English only and preserve all numeric values exactly as provided. Return exactly 3 bullet points with no markdown headings.",
            f"Metrics: {metrics}\nExplain best and worst campaign performance with cost discipline in exactly 3 short bullet points. Do not convert any VND values to other currencies.",
            fallback,
        )

    def run_product_strategy(self, metrics: dict[str, Any]) -> LLMResponse:
        fallback = (
            f"- Scale {metrics['best_selling_product']['name']} as the hero SKU.\n"
            f"- Repair demand for {metrics['worst_selling_product']['name']} with pricing, bundle, or landing-page tests.\n"
            "- Keep portfolio focus on revenue-leading models before widening assortment spend."
        )
        return self._complete(
            "Product Strategy Agent",
            "You identify product focus priorities using deterministic sales metrics. Respond in English only and preserve all numeric values exactly as provided. Return exactly 3 bullet points with no headings.",
            f"Metrics: {metrics}\nRecommend product focus and remediation priorities in exactly 3 short bullet points. Do not convert any VND values to other currencies.",
            fallback,
        )

    def run_insight_synthesizer(
        self,
        metrics: dict[str, Any],
        data_summary: str,
        market_summary: str,
        campaign_summary: str,
        product_summary: str,
    ) -> LLMResponse:
        fallback = (
            f"- {metrics['best_selling_product']['name']} is the clearest growth lever in the current portfolio.\n"
            "- Budget should move toward the highest-success channel before expanding total spend.\n"
            "- Market signals support AI capability and camera value as the strongest message themes."
        )
        return self._complete(
            "Insight Synthesizer Agent",
            "You synthesize database facts and market research into strategic conclusions for product and campaign planning. Respond in English only and preserve KPI values and currency units exactly. Return exactly 3 bullet points, each under 30 words.",
            (
                f"Metrics: {metrics}\n"
                f"Data Analyst: {data_summary}\n"
                f"Market Research: {market_summary}\n"
                f"Campaign Performance: {campaign_summary}\n"
                f"Product Strategy: {product_summary}\n"
                "Create exactly 3 concise strategic bullets. Do not convert any VND values to other currencies."
            ),
            fallback,
        )

    def build_recommendations(self, metrics: dict[str, Any]) -> list[Recommendation]:
        best_campaign = metrics["best_campaign"] or {}
        return [
            Recommendation(
                campaign_name="Obsidian AI Upgrade Sprint",
                target_audience="Performance-focused Millennials and upper-mass Gen Z buyers",
                product_focus=metrics["best_selling_product"]["name"],
                channel=best_campaign.get("channel", "TikTok"),
                budget_suggestion=f"Reallocate 15-20% of spend toward {best_campaign.get('channel', 'the top ROI channel')}",
                kpi_target=f"ROAS > {max((metrics['ROAS'] or 0) * 1.1, 1):.2f}x and conversion rate > {max((metrics['conversion_rate'] or 0) * 1.05, 0):.2%}",
                expected_impact="Higher revenue concentration on the strongest SKU with a 8-12% lift in attributed revenue if channel efficiency holds.",
                rationale="The best-selling SKU already has demand momentum, so campaign budget should amplify an asset with proven pull.",
                risk="If inventory or creative fatigue is already high, the incremental spend may hit diminishing returns.",
                confidence_level="Medium-High",
                action_items=[
                    "Refresh hero creative around AI productivity and camera proof points.",
                    "Shift spend in weekly increments instead of a one-time reallocation.",
                    "Review inventory coverage before scaling the winning channel.",
                ],
            ),
            Recommendation(
                campaign_name="Obsidian Recovery Playbook",
                target_audience="Price-sensitive mainstream buyers in underperforming segments",
                product_focus=metrics["worst_selling_product"]["name"],
                channel="Meta + search retargeting",
                budget_suggestion="Use a tightly controlled test budget with bundle or financing offers",
                kpi_target="Lift units sold by at least 15% without letting CPA rise above the current blended average",
                expected_impact="Clarifies whether the weakest SKU can recover through offer/message changes before broader budget is committed.",
                rationale="The weakest SKU needs a focused test rather than broad spend, using pricing and landing-page refinement to confirm whether the issue is offer, message, or audience.",
                risk="If the product-market fit is structurally weak, even a controlled test may not recover demand.",
                confidence_level="Medium",
                action_items=[
                    "Launch a limited bundle or financing test for the weakest SKU.",
                    "Compare conversion by audience segment before expanding spend.",
                    "Kill the test quickly if CPA rises above the blended average.",
                ],
            ),
            Recommendation(
                campaign_name="Obsidian Retention Flywheel",
                target_audience="Existing high-intent visitors and near-upgrade buyers",
                product_focus=metrics["best_selling_product"]["name"],
                channel="CRM + Paid Retargeting",
                budget_suggestion="Reserve 8-12% of spend for retargeting and CRM-assisted conversion sequences",
                kpi_target=f"Improve conversion rate to at least {max((metrics['conversion_rate'] or 0) * 1.08, 0):.2%} while protecting blended ROAS above {max((metrics['ROAS'] or 0) * 0.95, 1):.2f}x",
                expected_impact="Captures more value from existing demand before acquiring incremental top-of-funnel traffic.",
                rationale="The current dataset already shows strong sales velocity on hero SKUs, so retention and remarketing can monetize warm demand more efficiently than cold acquisition.",
                risk="If audience pools are too small or already saturated, incremental conversion lift may plateau quickly.",
                confidence_level="Medium-High",
                action_items=[
                    "Build a 7-day retargeting audience around hero SKU product views.",
                    "Pair retargeting with urgency or trade-in messaging.",
                    "Measure assisted conversions separately from prospecting campaigns.",
                ],
            ),
        ]
