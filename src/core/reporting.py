from __future__ import annotations

from typing import Any

from src.core.schemas import Recommendation


def format_currency(value: float | int | None) -> str:
    if value is None:
        return "KhÃ´ng kháº£ dá»¥ng"
    return f"{value:,.0f} VND"


class ReportExportTool:
    REQUIRED_SECTIONS = [
        "## 1. TÃ³m táº¯t Ä‘iá»u hÃ nh",
        "## 2. Nguá»“n dá»¯ liá»‡u",
        "## 3. Tá»•ng quan hiá»‡u quáº£ chiáº¿n dá»‹ch",
        "## 4. PhÃ¢n tÃ­ch hiá»‡u quáº£ sáº£n pháº©m",
        "## 5. TÃ­n hiá»‡u thá»‹ trÆ°á»ng vÃ  cÃ´ng nghá»‡",
        "## 6. Diá»…n giáº£i cÃ¡c biá»ƒu Ä‘á»“ chÃ­nh",
        "## 7. Insight chiáº¿n lÆ°á»£c",
        "## 8. Chiáº¿n dá»‹ch Ä‘á» xuáº¥t",
        "## 9. Káº¿ hoáº¡ch trá»ng tÃ¢m sáº£n pháº©m",
        "## 10. Rá»§i ro vÃ  giá»›i háº¡n",
        "## 11. HÃ nh Ä‘á»™ng tiáº¿p theo",
    ]

    def report_meets_contract(self, report_markdown: str) -> bool:
        required_markers = self.REQUIRED_SECTIONS + [
            "### SWOT",
            "- Má»©c Ä‘á»™ tin cáº­y:",
            "- TÃ¡c Ä‘á»™ng ká»³ vá»ng:",
            "- Háº¡ng má»¥c triá»ƒn khai:",
        ]
        return all(marker in report_markdown for marker in required_markers)

    def sanitize_report_markdown(self, report_markdown: str) -> str:
        cleaned = (report_markdown or "").strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        return cleaned

    def report_contract_prompt(self) -> str:
        recommended_campaign_block = [
            "## 8. Chiáº¿n dá»‹ch Ä‘á» xuáº¥t",
            "### <TÃªn chiáº¿n dá»‹ch 1>",
            "- Tá»‡p má»¥c tiÃªu: ...",
            "- Trá»ng tÃ¢m sáº£n pháº©m: ...",
            "- KÃªnh triá»ƒn khai: ...",
            "- Gá»£i Ã½ ngÃ¢n sÃ¡ch: ...",
            "- KPI má»¥c tiÃªu: ...",
            "- TÃ¡c Ä‘á»™ng ká»³ vá»ng: ...",
            "- Luáº­n Ä‘iá»ƒm chiáº¿n lÆ°á»£c: ...",
            "- Rá»§i ro chÃ­nh: ...",
            "- Má»©c Ä‘á»™ tin cáº­y: ...",
            "- Háº¡ng má»¥c triá»ƒn khai:",
            "  - ...",
            "### <TÃªn chiáº¿n dá»‹ch 2>",
            "- Tá»‡p má»¥c tiÃªu: ...",
            "- Trá»ng tÃ¢m sáº£n pháº©m: ...",
            "- KÃªnh triá»ƒn khai: ...",
            "- Gá»£i Ã½ ngÃ¢n sÃ¡ch: ...",
            "- KPI má»¥c tiÃªu: ...",
            "- TÃ¡c Ä‘á»™ng ká»³ vá»ng: ...",
            "- Luáº­n Ä‘iá»ƒm chiáº¿n lÆ°á»£c: ...",
            "- Rá»§i ro chÃ­nh: ...",
            "- Má»©c Ä‘á»™ tin cáº­y: ...",
            "- Háº¡ng má»¥c triá»ƒn khai:",
            "  - ...",
            "### <TÃªn chiáº¿n dá»‹ch 3>",
            "- Tá»‡p má»¥c tiÃªu: ...",
            "- Trá»ng tÃ¢m sáº£n pháº©m: ...",
            "- KÃªnh triá»ƒn khai: ...",
            "- Gá»£i Ã½ ngÃ¢n sÃ¡ch: ...",
            "- KPI má»¥c tiÃªu: ...",
            "- TÃ¡c Ä‘á»™ng ká»³ vá»ng: ...",
            "- Luáº­n Ä‘iá»ƒm chiáº¿n lÆ°á»£c: ...",
            "- Rá»§i ro chÃ­nh: ...",
            "- Má»©c Ä‘á»™ tin cáº­y: ...",
            "- Háº¡ng má»¥c triá»ƒn khai:",
            "  - ...",
        ]
        lines = [
            "# AI Marketing Intelligence Report",
            "",
            *self.REQUIRED_SECTIONS[:7],
            "### SWOT",
            "- Strengths: ...",
            "- Weaknesses: ...",
            "- Opportunities: ...",
            "- Threats: ...",
            "- Má»©c Ä‘á»™ tin cáº­y: ...",
            "",
            *recommended_campaign_block,
            "",
            *self.REQUIRED_SECTIONS[8:],
        ]
        return "\n".join(lines)

    def _build_swot(self, metrics: dict[str, Any], search_results: list[dict[str, Any]]) -> list[str]:
        best_campaign = metrics.get("best_campaign") or {}
        weakest_product = metrics["worst_selling_product"]["name"]
        best_product = metrics["best_selling_product"]["name"]
        opportunities = (
            "CÃ¡c tÃ­n hiá»‡u thá»‹ trÆ°á»ng gáº§n Ä‘Ã¢y liÃªn tá»¥c nháº¥n máº¡nh lá»£i Ã­ch AI vÃ  khÃ¡c biá»‡t hÃ³a camera trong phÃ¢n khÃºc smartphone."
            if search_results
            else "CÆ¡ há»™i thá»‹ trÆ°á»ng tá»« nguá»“n bÃªn ngoÃ i Ä‘ang cÃ³ Ä‘á»™ tin cáº­y tháº¥p vÃ¬ lÆ°á»£t cháº¡y nÃ y khÃ´ng láº¥y Ä‘Æ°á»£c evidence web trá»±c tiáº¿p."
        )
        return [
            f"- Strengths: {best_product} Ä‘ang dáº«n Ä‘áº§u doanh sá»‘, Ä‘á»“ng thá»i {best_campaign.get('campaign_name', 'chiáº¿n dá»‹ch máº¡nh nháº¥t hiá»‡n táº¡i')} Ä‘ang Ä‘áº·t chuáº©n vá» hiá»‡u quáº£ ROI.",
            f"- Weaknesses: {weakest_product} lÃ  SKU yáº¿u nháº¥t theo sáº£n lÆ°á»£ng; cÃ¡c chá»‰ sá»‘ CTR vÃ  CPC hiá»‡n chÆ°a cÃ³ trong schema dá»¯ liá»‡u.",
            f"- Opportunities: {opportunities}",
            "- Threats: Biáº¿n Ä‘á»™ng nguá»“n tÃ¬m kiáº¿m, thiáº¿u telemetry paid-media chi tiáº¿t vÃ  nguy cÆ¡ creative fatigue cÃ³ thá»ƒ lÃ m giáº£m Ä‘á»™ cháº¯c cháº¯n khi má»Ÿ rá»™ng ngÃ¢n sÃ¡ch.",
        ]

    def _build_confidence_level(self, search_results: list[dict[str, Any]], metrics: dict[str, Any]) -> str:
        if not search_results:
            return "Trung bÃ¬nh tháº¥p - KPI ná»™i bá»™ Ä‘á»§ máº¡nh nhÆ°ng thiáº¿u evidence thá»‹ trÆ°á»ng bÃªn ngoÃ i trong lÆ°á»£t cháº¡y nÃ y."
        if metrics.get("CTR") is None or metrics.get("CPC") is None:
            return "Trung bÃ¬nh - KPI thÆ°Æ¡ng máº¡i lÃ  dá»¯ liá»‡u táº¥t Ä‘á»‹nh nhÆ°ng chÆ°a cÃ³ chá»‰ sá»‘ click-level nhÆ° CTR vÃ  CPC trong schema."
        return "Cao - CÃ³ Ä‘áº§y Ä‘á»§ KPI táº¥t Ä‘á»‹nh vÃ  tÃ­n hiá»‡u thá»‹ trÆ°á»ng bÃªn ngoÃ i."

    def _build_market_signal_lines(self, search_results: list[dict[str, Any]], agent_outputs: dict[str, str]) -> list[str]:
        if not search_results:
            return [
                "- LÆ°á»£t cháº¡y nÃ y chÆ°a truy xuáº¥t Ä‘Æ°á»£c káº¿t quáº£ DDGS trá»±c tiáº¿p, nÃªn evidence thá»‹ trÆ°á»ng bÃªn ngoÃ i cÃ²n háº¡n cháº¿.",
                "- Trong bá»‘i cáº£nh nÃ y, nÃªn dÃ¹ng xu hÆ°á»›ng KPI ná»™i bá»™ lÃ m Ä‘áº§u vÃ o quyáº¿t Ä‘á»‹nh chÃ­nh.",
                "- NÃªn cháº¡y láº¡i pipeline khi káº¿t ná»‘i web search á»•n Ä‘á»‹nh trÆ°á»›c khi Ä‘iá»u chá»‰nh ngÃ¢n sÃ¡ch lá»›n theo xu hÆ°á»›ng thá»‹ trÆ°á»ng.",
            ]

        lines = []
        for item in search_results[:3]:
            snippet = item.get("snippet", "").strip()
            if len(snippet) > 220:
                snippet = snippet[:217].rstrip() + "..."
            title = item.get("title", "Nguá»“n chÆ°a Ä‘áº·t tÃªn").strip()
            lines.append(f"- {title}: {snippet} ({item.get('url', '').strip()})")

        agent_summary = (agent_outputs.get("Market Research Agent") or "").strip()
        if agent_summary:
            lines.append(f"- Tá»•ng há»£p phÃ¢n tÃ­ch: {agent_summary.splitlines()[0].lstrip('*- ').strip()}")
        return lines

    def _build_executive_summary(self, metrics: dict[str, Any], recommendations: list[Recommendation]) -> list[str]:
        lead = recommendations[0] if recommendations else None
        return [
            f"- Doanh thu Ä‘áº¡t {format_currency(metrics['revenue'])} tá»« {metrics['units_sold']:,} sáº£n pháº©m, vá»›i ROI {(metrics['ROI'] or 0):.2f}x vÃ  ROAS {(metrics['ROAS'] or 0):.2f}x.",
            f"- {metrics['best_selling_product']['name']} lÃ  SKU chá»§ lá»±c rÃµ rÃ ng nháº¥t, trong khi {metrics['worst_selling_product']['name']} cáº§n Ä‘Æ°á»£c Æ°u tiÃªn xá»­ lÃ½ Ä‘á»ƒ giáº£m tháº¥t thoÃ¡t tÄƒng trÆ°á»Ÿng.",
            f"- Æ¯u tiÃªn thÆ°Æ¡ng máº¡i ngay: {lead.campaign_name} qua kÃªnh {lead.channel}." if lead else "- Æ¯u tiÃªn thÆ°Æ¡ng máº¡i ngay: tÄƒng cÆ°á»ng cáº·p kÃªnh vÃ  SKU Ä‘ang cÃ³ hiá»‡u quáº£ tá»‘t nháº¥t.",
        ]

    def _build_campaign_overview(self, metrics: dict[str, Any]) -> list[str]:
        best = metrics["best_campaign"] or {}
        worst = metrics["worst_campaign"] or {}
        return [
            f"- Chiáº¿n dá»‹ch máº¡nh nháº¥t: {best.get('campaign_name', 'N/A')} trÃªn kÃªnh {best.get('channel', 'N/A')} vá»›i ROI {best.get('roi', 0):.2f} vÃ  Ä‘iá»ƒm hiá»‡u quáº£ {best.get('campaign_success_score', 0)}.",
            f"- Chiáº¿n dá»‹ch yáº¿u nháº¥t: {worst.get('campaign_name', 'N/A')} trÃªn kÃªnh {worst.get('channel', 'N/A')} vá»›i ROI {worst.get('roi', 0):.2f} vÃ  Ä‘iá»ƒm hiá»‡u quáº£ {worst.get('campaign_success_score', 0)}.",
            "- NÃªn Æ°u tiÃªn chuyá»ƒn ngÃ¢n sÃ¡ch sang cÃ¡c kÃªnh cÃ³ chuyá»ƒn Ä‘á»•i tá»‘t hÆ¡n trÆ°á»›c khi gia tÄƒng tá»•ng chi tiÃªu.",
        ]

    def _build_product_analysis(self, metrics: dict[str, Any]) -> list[str]:
        top_products = list(metrics["product_units"].items())[:3]
        leaders = ", ".join(f"{name} ({units} sáº£n pháº©m)" for name, units in top_products)
        return [
            f"- NhÃ³m sáº£n pháº©m dáº«n Ä‘áº§u hiá»‡n táº¡i: {leaders}.",
            f"- SKU chá»§ lá»±c: {metrics['best_selling_product']['name']}; SKU cáº§n phá»¥c há»“i: {metrics['worst_selling_product']['name']}.",
            f"- HÆ°á»›ng Æ°u tiÃªn danh má»¥c: {metrics['product_focus_recommendation']}",
        ]

    def _build_chart_interpretation(self, metrics: dict[str, Any]) -> list[str]:
        avg_selling_price = (metrics["revenue"] / metrics["units_sold"]) if metrics.get("units_sold") else None
        return [
            f"- Má»©c Ä‘á»™ táº­p trung doanh thu Ä‘ang á»Ÿ tráº¡ng thÃ¡i tÃ­ch cá»±c vá»›i tá»•ng doanh thu {format_currency(metrics['revenue'])} vÃ  lá»£i nhuáº­n {format_currency(metrics['profit'])}.",
            f"- Tá»· lá»‡ chuyá»ƒn Ä‘á»•i hiá»‡n lÃ  {(metrics['conversion_rate'] or 0):.2%}; giÃ¡ bÃ¡n trung bÃ¬nh Æ°á»›c tÃ­nh Ä‘áº¡t {format_currency(avg_selling_price)}.",
            f"- Äiá»ƒm hiá»‡u quáº£ chiáº¿n dá»‹ch trung bÃ¬nh lÃ  {metrics['campaign_success_score']['average']}, cho tháº¥y nÃªn má»Ÿ rá»™ng cÃ³ chá»n lá»c thay vÃ¬ tÄƒng chi tiÃªu Ä‘áº¡i trÃ .",
        ]

    def _build_strategic_insights(self, metrics: dict[str, Any], search_results: list[dict[str, Any]], recommendations: list[Recommendation]) -> list[str]:
        message_theme = "AI vÃ  khÃ¡c biá»‡t hÃ³a camera" if search_results else "hiá»‡u quáº£ SKU chá»§ lá»±c vÃ  ká»· luáº­t chuyá»ƒn Ä‘á»•i"
        lead = recommendations[0] if recommendations else None
        return [
            f"- TÄƒng trÆ°á»Ÿng nÃªn xoay quanh {metrics['best_selling_product']['name']} vÃ¬ Ä‘Ã¢y lÃ  SKU Ä‘ang dáº«n dáº¯t nhu cáº§u rÃµ rÃ ng nháº¥t mÃ  chÆ°a cáº§n tÄƒng chi tiÃªu toÃ n danh má»¥c.",
            f"- Chá»§ Ä‘á» thÃ´ng Ä‘iá»‡p cÃ³ lá»±c nháº¥t hiá»‡n táº¡i lÃ  {message_theme}, dá»±a trÃªn tÃ­n hiá»‡u thá»‹ trÆ°á»ng vÃ  hiá»‡u quáº£ sáº£n pháº©m.",
            f"- HÃ nh Ä‘á»™ng ngáº¯n háº¡n cÃ³ Ä‘á»™ cháº¯c cháº¯n cao nháº¥t: {lead.campaign_name}." if lead else "- HÃ nh Ä‘á»™ng ngáº¯n háº¡n cÃ³ Ä‘á»™ cháº¯c cháº¯n cao nháº¥t: cá»§ng cá»‘ cáº·p kÃªnh vÃ  SKU Ä‘ang dáº«n Ä‘áº§u.",
        ]

    def _build_product_focus_plan(self, metrics: dict[str, Any], recommendations: list[Recommendation]) -> list[str]:
        lines = [
            f"- Äáº©y máº¡nh {metrics['best_selling_product']['name']} nhÆ° SKU chá»§ lá»±c trÃªn cÃ¡c kÃªnh cÃ³ hiá»‡u quáº£ cao nháº¥t.",
            f"- Kiá»ƒm soÃ¡t rá»§i ro suy giáº£m cá»§a {metrics['worst_selling_product']['name']} báº±ng thá»­ nghiá»‡m Æ°u Ä‘Ã£i vÃ  audience test cÃ³ giá»›i háº¡n.",
        ]
        if len(recommendations) >= 2:
            lines.append(f"- TrÃ¬nh tá»± triá»ƒn khai nÃªn báº¯t Ä‘áº§u vá»›i {recommendations[0].campaign_name}, sau Ä‘Ã³ Ä‘áº¿n {recommendations[1].campaign_name}.")
        elif recommendations:
            lines.append(f"- Æ¯u tiÃªn triá»ƒn khai Ä‘áº§u tiÃªn: {recommendations[0].campaign_name}.")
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
            "# AI Marketing Intelligence Report",
            "",
            "## 1. TÃ³m táº¯t Ä‘iá»u hÃ nh",
            *self._build_executive_summary(metrics, recommendations),
            "",
            "## 2. Nguá»“n dá»¯ liá»‡u",
            "- CÆ¡ sá»Ÿ dá»¯ liá»‡u SQLite marketing: sales, marketing_campaigns, social_sentiment, competitor_products, sales_performance",
            f"- MÃ£ lÆ°á»£t cháº¡y pipeline: `{run_id}`",
            f"- Sá»‘ káº¿t quáº£ DDGS thu Ä‘Æ°á»£c: {len(search_results)}",
            "",
            "## 3. Tá»•ng quan hiá»‡u quáº£ chiáº¿n dá»‹ch",
            *self._build_campaign_overview(metrics),
            "",
            "## 4. PhÃ¢n tÃ­ch hiá»‡u quáº£ sáº£n pháº©m",
            *self._build_product_analysis(metrics),
            "",
            "## 5. TÃ­n hiá»‡u thá»‹ trÆ°á»ng vÃ  cÃ´ng nghá»‡",
            *self._build_market_signal_lines(search_results, agent_outputs),
            "",
            "## 6. Diá»…n giáº£i cÃ¡c biá»ƒu Ä‘á»“ chÃ­nh",
            *self._build_chart_interpretation(metrics),
            "",
            "## 7. Insight chiáº¿n lÆ°á»£c",
            *self._build_strategic_insights(metrics, search_results, recommendations),
            "",
            "### SWOT",
            *self._build_swot(metrics, search_results),
            "",
            f"- Má»©c Ä‘á»™ tin cáº­y: {self._build_confidence_level(search_results, metrics)}",
            "",
            "## 8. Chiáº¿n dá»‹ch Ä‘á» xuáº¥t",
        ]

        for recommendation in recommendations:
            lines.extend(
                [
                    f"### {recommendation.campaign_name}",
                    f"- Tá»‡p má»¥c tiÃªu: {recommendation.target_audience}",
                    f"- Trá»ng tÃ¢m sáº£n pháº©m: {recommendation.product_focus}",
                    f"- KÃªnh triá»ƒn khai: {recommendation.channel}",
                    f"- Gá»£i Ã½ ngÃ¢n sÃ¡ch: {recommendation.budget_suggestion}",
                    f"- KPI má»¥c tiÃªu: {recommendation.kpi_target}",
                    f"- TÃ¡c Ä‘á»™ng ká»³ vá»ng: {recommendation.expected_impact}",
                    f"- Luáº­n Ä‘iá»ƒm chiáº¿n lÆ°á»£c: {recommendation.rationale}",
                    f"- Rá»§i ro chÃ­nh: {recommendation.risk}",
                    f"- Má»©c Ä‘á»™ tin cáº­y: {recommendation.confidence_level}",
                    "- Háº¡ng má»¥c triá»ƒn khai:",
                ]
            )
            lines.extend([f"  - {item}" for item in recommendation.action_items])
            lines.append("")

        lines.extend(
            [
                "## 9. Káº¿ hoáº¡ch trá»ng tÃ¢m sáº£n pháº©m",
                *self._build_product_focus_plan(metrics, recommendations),
                "",
                "## 10. Rá»§i ro vÃ  giá»›i háº¡n",
                "- Chá»‰ sá»‘ CTR vÃ  CPC chÆ°a kháº£ dá»¥ng vÃ¬ schema hiá»‡n táº¡i chÆ°a cÃ³ trÆ°á»ng click hoáº·c impression.",
                f"- Lá»£i nhuáº­n Ä‘ang Ä‘Æ°á»£c tÃ­nh theo cÃ´ng thá»©c doanh thu trá»« tá»•ng chi marketing ({format_currency(metrics['total_marketing_spend'])}); hiá»‡n chÆ°a cÃ³ dá»¯ liá»‡u giÃ¡ vá»‘n sáº£n pháº©m.",
                "- Market research phá»¥ thuá»™c vÃ o DDGS nÃªn cÃ³ thá»ƒ thiáº¿u tÃ­n hiá»‡u náº¿u nhÃ  cung cáº¥p bá»‹ giá»›i háº¡n hoáº·c máº¡ng khÃ´ng á»•n Ä‘á»‹nh.",
                "",
                "## 11. HÃ nh Ä‘á»™ng tiáº¿p theo",
                "1. XÃ¡c nháº­n tá»“n kho vÃ  nÄƒng lá»±c sÃ¡ng táº¡o trÆ°á»›c khi dá»‹ch chuyá»ƒn ngÃ¢n sÃ¡ch sang Ä‘á» xuáº¥t SKU chá»§ lá»±c.",
                "2. Bá»• sung trÆ°á»ng click vÃ  impression vÃ o schema chiáº¿n dá»‹ch Ä‘á»ƒ nÃ¢ng CTR vÃ  CPC thÃ nh chá»‰ sá»‘ háº¡ng nháº¥t.",
                "3. Cháº¡y láº¡i pipeline sau Ä‘á»£t dá»¯ liá»‡u paid-media vÃ  sales tiáº¿p theo Ä‘á»ƒ xÃ¡c nháº­n liá»‡u vá»‹ trÃ­ dáº«n Ä‘áº§u ROI cÃ³ cÃ²n Ä‘Æ°á»£c duy trÃ¬ hay khÃ´ng.",
            ]
        )

        if search_results:
            lines.extend(["", "### Ghi chÃº nguá»“n DDGS"])
            for item in search_results[:5]:
                lines.append(f"- [{item['title']}]({item['url']}) - truy xuáº¥t lÃºc {item['retrieved_at']}")

        return "\n".join(lines)

