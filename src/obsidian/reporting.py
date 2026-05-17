from __future__ import annotations

from typing import Any

from src.obsidian.schemas import Recommendation


def format_currency(value: float | int | None) -> str:
    if value is None:
        return "Unavailable"
    return f"{value:,.0f} VND"


class ReportExportTool:
    REQUIRED_SECTIONS = [
        "## 1. Executive Summary",
        "## 2. Data Sources",
        "## 3. Campaign Performance Overview",
        "## 4. Product Performance Analysis",
        "## 5. Market & Technology Signals",
        "## 6. Key Charts Interpretation",
        "## 7. Strategic Insights",
        "## 8. Recommended Campaigns",
        "## 9. Product Focus Plan",
        "## 10. Risks & Limitations",
        "## 11. Next Actions",
    ]

    def report_meets_contract(self, report_markdown: str) -> bool:
        required_markers = self.REQUIRED_SECTIONS + [
            "### SWOT",
            "- Confidence level:",
            "- Expected impact:",
            "- Action items:",
        ]
        return all(marker in report_markdown for marker in required_markers)

    def _build_swot(self, metrics: dict[str, Any], search_results: list[dict[str, Any]]) -> list[str]:
        best_campaign = metrics.get("best_campaign") or {}
        weakest_product = metrics["worst_selling_product"]["name"]
        best_product = metrics["best_selling_product"]["name"]
        opportunities = (
            "AI feature positioning and camera-led differentiation appear repeatedly in recent market signal retrievals."
            if search_results
            else "External market opportunities are low-confidence because DDGS returned no live evidence in this run."
        )
        return [
            f"- Strengths: {best_product} leads units sold, and {best_campaign.get('campaign_name', 'the top campaign')} currently sets the benchmark for ROI efficiency.",
            f"- Weaknesses: {weakest_product} is the weakest SKU by volume, and CTR/CPC remain unavailable in the current schema.",
            f"- Opportunities: {opportunities}",
            "- Threats: Search-provider instability, incomplete paid-media telemetry, and creative fatigue can reduce confidence in channel scaling decisions.",
        ]

    def _build_confidence_level(self, search_results: list[dict[str, Any]], metrics: dict[str, Any]) -> str:
        if not search_results:
            return "Medium-Low - internal KPI data is strong, but external market evidence was unavailable in this run."
        if metrics.get("CTR") is None or metrics.get("CPC") is None:
            return "Medium - commercial KPIs are deterministic, but click-level acquisition metrics are missing from the schema."
        return "High - deterministic KPIs and external signals are both available."

    def _build_market_signal_lines(self, search_results: list[dict[str, Any]], agent_outputs: dict[str, str]) -> list[str]:
        if not search_results:
            return [
                "- No live DDGS results were available in this run, so external market evidence is limited.",
                "- Use the internal KPI trendline as the primary decision input until live search retrieval succeeds.",
                "- Re-run the pipeline with DDGS connectivity restored before making large budget shifts tied to market momentum.",
            ]

        lines = []
        for item in search_results[:3]:
            snippet = item.get("snippet", "").strip()
            if len(snippet) > 220:
                snippet = snippet[:217].rstrip() + "..."
            title = item.get("title", "Untitled source").strip()
            lines.append(f"- {title}: {snippet} ({item.get('url', '').strip()})")

        agent_summary = (agent_outputs.get("Market Research Agent") or "").strip()
        if agent_summary:
            lines.append(f"- Analyst synthesis: {agent_summary.splitlines()[0].lstrip('*- ').strip()}")
        return lines

    def _build_executive_summary(self, metrics: dict[str, Any], recommendations: list[Recommendation]) -> list[str]:
        lead = recommendations[0] if recommendations else None
        return [
            f"- Revenue reached {format_currency(metrics['revenue'])} from {metrics['units_sold']:,} units, with ROI at {(metrics['ROI'] or 0):.2f}x and ROAS at {(metrics['ROAS'] or 0):.2f}x.",
            f"- {metrics['best_selling_product']['name']} is the clearest hero SKU, while {metrics['worst_selling_product']['name']} remains the main remediation priority.",
            f"- Immediate commercial priority: {lead.campaign_name} via {lead.channel}." if lead else "- Immediate commercial priority: scale the top-performing channel and SKU pair.",
        ]

    def _build_campaign_overview(self, metrics: dict[str, Any]) -> list[str]:
        best = metrics["best_campaign"] or {}
        worst = metrics["worst_campaign"] or {}
        return [
            f"- Best campaign: {best.get('campaign_name', 'N/A')} on {best.get('channel', 'N/A')} with ROI {best.get('roi', 0):.2f} and success score {best.get('campaign_success_score', 0)}.",
            f"- Weakest campaign: {worst.get('campaign_name', 'N/A')} on {worst.get('channel', 'N/A')} with ROI {worst.get('roi', 0):.2f} and success score {worst.get('campaign_success_score', 0)}.",
            "- Budget should move toward high-conversion channels before total spend is increased.",
        ]

    def _build_product_analysis(self, metrics: dict[str, Any]) -> list[str]:
        top_products = list(metrics["product_units"].items())[:3]
        leaders = ", ".join(f"{name} ({units} units)" for name, units in top_products)
        return [
            f"- Portfolio leaders: {leaders}.",
            f"- Hero SKU: {metrics['best_selling_product']['name']}; remediation SKU: {metrics['worst_selling_product']['name']}.",
            f"- Recommended portfolio move: {metrics['product_focus_recommendation']}",
        ]

    def _build_chart_interpretation(self, metrics: dict[str, Any]) -> list[str]:
        avg_selling_price = (metrics["revenue"] / metrics["units_sold"]) if metrics.get("units_sold") else None
        return [
            f"- Revenue concentration remains healthy with total revenue at {format_currency(metrics['revenue'])} and profit at {format_currency(metrics['profit'])}.",
            f"- Conversion rate is {(metrics['conversion_rate'] or 0):.2%}; average selling price is {format_currency(avg_selling_price)}.",
            f"- Average campaign success score is {metrics['campaign_success_score']['average']}, indicating selective scaling is safer than broad spend expansion.",
        ]

    def _build_strategic_insights(self, metrics: dict[str, Any], search_results: list[dict[str, Any]], recommendations: list[Recommendation]) -> list[str]:
        message_theme = "AI capability and camera-led differentiation" if search_results else "hero-SKU efficiency and conversion discipline"
        lead = recommendations[0] if recommendations else None
        return [
            f"- Growth should center on {metrics['best_selling_product']['name']} because it leads current demand without requiring a portfolio-wide spend increase.",
            f"- The strongest messaging theme is {message_theme}, based on current market signals and product performance.",
            f"- Highest-confidence near-term move: {lead.campaign_name}." if lead else "- Highest-confidence near-term move: reinforce the top-performing channel and SKU pair.",
        ]

    def _build_product_focus_plan(self, metrics: dict[str, Any], recommendations: list[Recommendation]) -> list[str]:
        lines = [
            f"- Scale {metrics['best_selling_product']['name']} as the hero SKU across the highest-efficiency channel mix.",
            f"- Contain downside risk on {metrics['worst_selling_product']['name']} through controlled offer and audience tests.",
        ]
        if len(recommendations) >= 2:
            lines.append(f"- Sequence execution: {recommendations[0].campaign_name} first, then {recommendations[1].campaign_name}.")
        elif recommendations:
            lines.append(f"- Sequence execution should begin with {recommendations[0].campaign_name}.")
        return lines

    def build_report(
        self,
        run_id: str,
        metrics: dict[str, Any],
        agent_outputs: dict[str, str],
        search_results: list[dict[str, Any]],
        recommendations: list[Recommendation],
    ) -> str:
        lines = [
            "# Obsidian Intelligence Report",
            "",
            "## 1. Executive Summary",
            *self._build_executive_summary(metrics, recommendations),
            "",
            "## 2. Data Sources",
            "- SQLite marketing database: sales, marketing_campaigns, social_sentiment, competitor_products, sales_performance",
            f"- Pipeline run id: `{run_id}`",
            f"- DDGS results retrieved: {len(search_results)}",
            "",
            "## 3. Campaign Performance Overview",
            *self._build_campaign_overview(metrics),
            "",
            "## 4. Product Performance Analysis",
            *self._build_product_analysis(metrics),
            "",
            "## 5. Market & Technology Signals",
            *self._build_market_signal_lines(search_results, agent_outputs),
            "",
            "## 6. Key Charts Interpretation",
            *self._build_chart_interpretation(metrics),
            "",
            "## 7. Strategic Insights",
            *self._build_strategic_insights(metrics, search_results, recommendations),
            "",
            "### SWOT",
            *self._build_swot(metrics, search_results),
            "",
            f"- Confidence level: {self._build_confidence_level(search_results, metrics)}",
            "",
            "## 8. Recommended Campaigns",
        ]

        for recommendation in recommendations:
            lines.extend(
                [
                    f"### {recommendation.campaign_name}",
                    f"- Target audience: {recommendation.target_audience}",
                    f"- Product focus: {recommendation.product_focus}",
                    f"- Channel: {recommendation.channel}",
                    f"- Budget suggestion: {recommendation.budget_suggestion}",
                    f"- KPI target: {recommendation.kpi_target}",
                    f"- Expected impact: {recommendation.expected_impact}",
                    f"- Rationale: {recommendation.rationale}",
                    f"- Risk: {recommendation.risk}",
                    f"- Confidence level: {recommendation.confidence_level}",
                    "- Action items:",
                ]
            )
            lines.extend([f"  - {item}" for item in recommendation.action_items])
            lines.append("")

        lines.extend(
            [
                "## 9. Product Focus Plan",
                *self._build_product_focus_plan(metrics, recommendations),
                "",
                "## 10. Risks & Limitations",
                "- CTR and CPC are unavailable because the current schema does not include click/impression fields.",
                f"- Profit is computed as revenue minus total marketing spend ({format_currency(metrics['total_marketing_spend'])}); product cost of goods is not available.",
                "- Market research depends on DDGS and may return fewer signals if the search provider throttles or the network is unavailable.",
                "",
                "## 11. Next Actions",
                "1. Validate inventory coverage and creative capacity before shifting budget toward the hero SKU recommendation.",
                "2. Add click/impression fields to the campaign schema so CTR and CPC can be promoted from missing to first-class metrics.",
                "3. Re-run the pipeline after the next paid-media and sales batch lands to confirm whether ROI leadership persists.",
            ]
        )

        if search_results:
            lines.extend(["", "### DDGS Source Notes"])
            for item in search_results[:5]:
                lines.append(f"- [{item['title']}]({item['url']}) - retrieved {item['retrieved_at']}")

        return "\n".join(lines)
