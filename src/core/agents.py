from __future__ import annotations

from typing import Any

from src.core.llm import LLMResponse, ModelRouterTool
from src.core.reporting import ReportExportTool
from src.core.schemas import Recommendation


MARKETING_SYSTEM_CONSTRAINT = (
    "Báº¡n lÃ  má»™t ChuyÃªn gia phÃ¢n tÃ­ch dá»¯ liá»‡u Marketing cao cáº¥p. "
    "Báº¡n chá»‰ Ä‘Æ°á»£c phÃ©p tráº£ lá»i hoÃ n toÃ n báº±ng TIáº¾NG VIá»†T, sá»­ dá»¥ng thuáº­t ngá»¯ marketing chuyÃªn nghiá»‡p, "
    "giá»¯ nguyÃªn má»i giÃ¡ trá»‹ sá»‘ vÃ  Ä‘Æ¡n vá»‹ tiá»n tá»‡ VND nhÆ° Ä‘Ã£ cung cáº¥p. "
    "Náº¿u dá»¯ liá»‡u hoáº·c evidence khÃ´ng Ä‘á»§, pháº£i nÃ³i rÃµ dá»¯ liá»‡u chÆ°a Ä‘á»§ vÃ  tuyá»‡t Ä‘á»‘i khÃ´ng tá»± bá»‹a chá»‰ sá»‘."
)

CONCISE_RESPONSE_CONSTRAINT = (
    "HÃ£y tráº£ lá»i cá»±c ká»³ ngáº¯n gá»n, cÃ´ Ä‘á»ng. Táº­p trung vÃ o sá»‘ liá»‡u thá»±c táº¿. "
    "Tuyá»‡t Ä‘á»‘i khÃ´ng viáº¿t dÃ²ng dÃ i, khÃ´ng láº·p láº¡i luáº­n Ä‘iá»ƒm. "
    "Tá»•ng Ä‘á»™ dÃ i cÃ¢u tráº£ lá»i khÃ´ng vÆ°á»£t quÃ¡ 300 tá»«."
)


class MarketingAgents:
    AGENT_SEQUENCE = [
        "Data Analyst Agent",
        "Market Research Agent",
        "Campaign Performance Agent",
        "Product Strategy Agent",
        "Insight Synthesizer Agent",
    ]

    def __init__(self, router: ModelRouterTool) -> None:
        self.router = router

    @staticmethod
    def build_report_writer_system_prompt(report_exporter: ReportExportTool) -> str:
        return (
            f"{MARKETING_SYSTEM_CONSTRAINT} "
            "Báº¡n lÃ  Report Writer Agent cá»§a AI Marketing Workspace. "
            f"{CONCISE_RESPONSE_CONSTRAINT} "
            "Báº¡n PHáº¢I trÃ¬nh bÃ y bÃ¡o cÃ¡o chÃ­nh xÃ¡c theo cáº¥u trÃºc Ä‘á»‹nh dáº¡ng sau, "
            "khÃ´ng Ä‘Æ°á»£c tá»± Ã½ thÃªm, bá»›t, Ä‘á»•i tÃªn hoáº·c Ä‘áº£o thá»© tá»± tiÃªu Ä‘á». "
            "Báº¡n chá»‰ Ä‘Æ°á»£c tráº£ vá» DUY NHáº¤T ná»™i dung Markdown sáº¡ch cá»§a bÃ¡o cÃ¡o hoÃ n chá»‰nh, "
            "khÃ´ng Ä‘Æ°á»£c bá»c báº±ng ```markdown, khÃ´ng thÃªm lá»i dáº«n nháº­p, khÃ´ng thÃªm ghi chÃº cuá»‘i trang, "
            "khÃ´ng thÃªm pháº§n giáº£i thÃ­ch ngoÃ i bÃ¡o cÃ¡o. "
            "Náº¿u dá»¯ liá»‡u khÃ´ng Ä‘á»§, váº«n pháº£i giá»¯ nguyÃªn cáº¥u trÃºc vÃ  ghi rÃµ dá»¯ liá»‡u chÆ°a Ä‘á»§ ngay táº¡i má»¥c liÃªn quan. "
            "Má»—i má»¥c chá»‰ nÃªn cÃ³ 1-2 cÃ¢u hoáº·c 1-2 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n. "
            "Cáº¥u trÃºc báº¯t buá»™c:\n"
            f"{report_exporter.report_contract_prompt()}"
        )

    @staticmethod
    def build_report_writer_user_prompt(
        metrics: dict[str, Any],
        outputs: dict[str, str],
        routed_context: str,
        recommendations: list[Recommendation],
    ) -> str:
        return (
            "HÃ£y viáº¿t bÃ¡o cÃ¡o cuá»‘i cÃ¹ng theo ÄÃšNG contract Ä‘Ã£ Ä‘Æ°á»£c cung cáº¥p.\n"
            "RÃ ng buá»™c Ä‘á»‹nh dáº¡ng báº¯t buá»™c:\n"
            "- DÃ²ng Ä‘áº§u tiÃªn pháº£i lÃ  `# AI Marketing Intelligence Report`.\n"
            "- Pháº£i cÃ³ Ä‘á»§ 11 Ä‘á» má»¥c `## 1` Ä‘áº¿n `## 11` theo Ä‘Ãºng chÃ­nh táº£ vÃ  thá»© tá»±.\n"
            "- Trong má»¥c `## 7. Insight chiáº¿n lÆ°á»£c` báº¯t buá»™c cÃ³ `### SWOT` vÃ  dÃ²ng `- Má»©c Ä‘á»™ tin cáº­y:`.\n"
            "- Trong má»—i chiáº¿n dá»‹ch á»Ÿ má»¥c `## 8. Chiáº¿n dá»‹ch Ä‘á» xuáº¥t` báº¯t buá»™c cÃ³ cÃ¡c dÃ²ng `- TÃ¡c Ä‘á»™ng ká»³ vá»ng:` vÃ  `- Háº¡ng má»¥c triá»ƒn khai:`.\n"
            "- Chá»‰ tráº£ vá» Markdown thuáº§n, khÃ´ng dÃ¹ng code fence.\n\n"
            f"Metrics: {metrics}\n"
            f"Data Analyst: {outputs['Data Analyst Agent']}\n"
            f"Market Research: {outputs['Market Research Agent']}\n"
            f"Campaign Performance: {outputs['Campaign Performance Agent']}\n"
            f"Product Strategy: {outputs['Product Strategy Agent']}\n"
            f"Insight Synthesis: {outputs['Insight Synthesizer Agent']}\n"
            f"Ngá»¯ cáº£nh evidence Ä‘Ã£ truy xuáº¥t: {routed_context}\n"
            f"Recommendations: {[item.model_dump() for item in recommendations]}"
        )

    def _complete(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        fallback: str,
        routed_context: str = "",
    ) -> LLMResponse:
        if routed_context:
            user_prompt = f"{user_prompt}\n\nNgá»¯ cáº£nh evidence Ä‘Ã£ truy xuáº¥t:\n{routed_context}"
        return self.router.complete(
            agent_name=agent_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            fallback_builder=lambda: fallback,
        )

    def run_data_analyst(self, metrics: dict[str, Any], routed_context: str = "") -> LLMResponse:
        fallback = (
            f"- Doanh thu Ä‘áº¡t {metrics['revenue']:,.0f} VND tá»« {metrics['units_sold']:,} sáº£n pháº©m Ä‘Ã£ bÃ¡n.\n"
            f"- ROAS hiá»‡n táº¡i lÃ  {metrics['ROAS']:.2f}x vÃ  ROI lÃ  {metrics['ROI']:.2f}x trÃªn ngÃ¢n sÃ¡ch marketing.\n"
            f"- {metrics['best_selling_product']['name']} Ä‘ang dáº«n Ä‘áº§u doanh sá»‘, cÃ²n {metrics['worst_selling_product']['name']} lÃ  SKU cáº§n Æ°u tiÃªn cáº£i thiá»‡n."
        )
        return self._complete(
            "Data Analyst Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                f"{CONCISE_RESPONSE_CONSTRAINT} "
                "Nhiá»‡m vá»¥ cá»§a báº¡n lÃ  diá»…n giáº£i KPI táº¥t Ä‘á»‹nh cho cáº¥p quáº£n lÃ½ marketing. "
                "Tráº£ vá» Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n, khÃ´ng thÃªm tiÃªu Ä‘á»."
            ),
            f"TÃ³m táº¯t bá»™ KPI sau thÃ nh Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n: {metrics}",
            fallback,
            routed_context=routed_context,
        )

    def run_market_research(
        self,
        topic: str,
        search_results: list[dict[str, Any]],
        routed_context: str = "",
    ) -> LLMResponse:
        if search_results:
            references = "\n".join(
                f"- {item['title']} | {item['url']} | {item['snippet']} | {item['retrieved_at']}"
                for item in search_results[:5]
            )
            fallback = (
                "- CÃ¡c thÃ´ng Ä‘iá»‡p xoay quanh AI vÃ  khÃ¡c biá»‡t hÃ³a tráº£i nghiá»‡m camera tiáº¿p tá»¥c xuáº¥t hiá»‡n ná»•i báº­t trong tÃ­n hiá»‡u thá»‹ trÆ°á»ng gáº§n Ä‘Ã¢y.\n"
                "- Äá»‹nh vá»‹ phÃ¢n khÃºc cao cáº¥p váº«n kháº£ thi náº¿u lá»£i Ã­ch sáº£n pháº©m Ä‘Æ°á»£c chá»©ng minh rÃµ rÃ ng trong thÃ´ng Ä‘iá»‡p.\n"
                "- Ãp lá»±c cáº¡nh tranh cÃ²n cao, vÃ¬ váº­y cháº¥t lÆ°á»£ng thÃ´ng Ä‘iá»‡p vÃ  sÃ¡ng táº¡o váº«n quan trá»ng ngang vá»›i Ä‘á»™ phá»§ tÃ­nh nÄƒng."
            )
        else:
            references = "KhÃ´ng cÃ³ káº¿t quáº£ tÃ¬m kiáº¿m DDGS kháº£ dá»¥ng trong lÆ°á»£t cháº¡y nÃ y."
            fallback = (
                "- Hiá»‡n chÆ°a cÃ³ káº¿t quáº£ tÃ¬m kiáº¿m thá»‹ trÆ°á»ng trá»±c tiáº¿p tá»« DDGS trong lÆ°á»£t cháº¡y nÃ y.\n"
                "- VÃ¬ thiáº¿u evidence bÃªn ngoÃ i, cáº§n Æ°u tiÃªn Ä‘á»c KPI ná»™i bá»™ trÆ°á»›c khi thay Ä‘á»•i ngÃ¢n sÃ¡ch lá»›n.\n"
                "- NÃªn cháº¡y láº¡i khi truy xuáº¥t web hoáº¡t Ä‘á»™ng á»•n Ä‘á»‹nh Ä‘á»ƒ xÃ¡c thá»±c xu hÆ°á»›ng thá»‹ trÆ°á»ng."
            )

        return self._complete(
            "Market Research Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                f"{CONCISE_RESPONSE_CONSTRAINT} "
                "Báº¡n chá»‰ Ä‘Æ°á»£c tÃ³m táº¯t tÃ­n hiá»‡u thá»‹ trÆ°á»ng dá»±a trÃªn nguá»“n Ä‘Ã£ cho. "
                "Tráº£ vá» Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n; náº¿u evidence trá»‘ng thÃ¬ pháº£i nÃ³i rÃµ chÆ°a Ä‘á»§ cÄƒn cá»©."
            ),
            f"Chá»§ Ä‘á»: {topic}\nNguá»“n tÃ¬m kiáº¿m:\n{references}\nHÃ£y táº¡o Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng sÃºc tÃ­ch vá» tÃ­n hiá»‡u thá»‹ trÆ°á»ng.",
            fallback,
            routed_context=routed_context,
        )

    def run_campaign_performance(self, metrics: dict[str, Any], routed_context: str = "") -> LLMResponse:
        best = metrics["best_campaign"] or {}
        worst = metrics["worst_campaign"] or {}
        fallback = (
            f"- {best.get('campaign_name', 'KhÃ´ng cÃ³ chiáº¿n dá»‹ch')} Ä‘ang dáº«n Ä‘áº§u vá»›i Ä‘iá»ƒm hiá»‡u quáº£ {best.get('campaign_success_score', 0)} vÃ  ROI {best.get('roi', 0)}.\n"
            f"- {worst.get('campaign_name', 'KhÃ´ng cÃ³ chiáº¿n dá»‹ch')} Ä‘ang yáº¿u nháº¥t vÃ  cáº§n kiá»ƒm soÃ¡t chi tiÃªu cháº·t hÆ¡n.\n"
            "- NÃªn dá»“n ngÃ¢n sÃ¡ch sang kÃªnh cÃ³ chuyá»ƒn Ä‘á»•i tá»‘t hÆ¡n trÆ°á»›c khi má»Ÿ rá»™ng tá»•ng ngÃ¢n sÃ¡ch."
        )
        return self._complete(
            "Campaign Performance Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                f"{CONCISE_RESPONSE_CONSTRAINT} "
                "Báº¡n Ä‘Ã¡nh giÃ¡ hiá»‡u quáº£ chiáº¿n dá»‹ch báº±ng ROI, ROAS, chuyá»ƒn Ä‘á»•i vÃ  chi phÃ­. "
                "Tráº£ vá» Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n, khÃ´ng thÃªm tiÃªu Ä‘á»."
            ),
            f"Metrics: {metrics}\nHÃ£y giáº£i thÃ­ch chiáº¿n dá»‹ch máº¡nh nháº¥t vÃ  yáº¿u nháº¥t báº±ng Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n.",
            fallback,
            routed_context=routed_context,
        )

    def run_product_strategy(self, metrics: dict[str, Any], routed_context: str = "") -> LLMResponse:
        fallback = (
            f"- TÄƒng Æ°u tiÃªn cho {metrics['best_selling_product']['name']} nhÆ° SKU chá»§ lá»±c cá»§a giai Ä‘oáº¡n tá»›i.\n"
            f"- Cáº§n kháº¯c phá»¥c nhu cáº§u cá»§a {metrics['worst_selling_product']['name']} báº±ng thá»­ nghiá»‡m giÃ¡, bundle hoáº·c landing page.\n"
            "- NÃªn giá»¯ trá»ng tÃ¢m danh má»¥c vÃ o cÃ¡c sáº£n pháº©m mang doanh thu cao trÆ°á»›c khi má»Ÿ rá»™ng thÃªm SKU."
        )
        return self._complete(
            "Product Strategy Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                f"{CONCISE_RESPONSE_CONSTRAINT} "
                "Báº¡n xÃ¡c Ä‘á»‹nh Æ°u tiÃªn sáº£n pháº©m tá»« dá»¯ liá»‡u bÃ¡n hÃ ng táº¥t Ä‘á»‹nh. "
                "Tráº£ vá» Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n, khÃ´ng thÃªm tiÃªu Ä‘á»."
            ),
            f"Metrics: {metrics}\nHÃ£y Ä‘á» xuáº¥t Æ°u tiÃªn sáº£n pháº©m vÃ  hÆ°á»›ng xá»­ lÃ½ báº±ng Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng ngáº¯n.",
            fallback,
            routed_context=routed_context,
        )

    def run_insight_synthesizer(
        self,
        metrics: dict[str, Any],
        data_summary: str,
        market_summary: str,
        campaign_summary: str,
        product_summary: str,
        routed_context: str = "",
    ) -> LLMResponse:
        fallback = (
            f"- {metrics['best_selling_product']['name']} hiá»‡n lÃ  Ä‘Ã²n báº©y tÄƒng trÆ°á»Ÿng rÃµ rÃ ng nháº¥t trong danh má»¥c.\n"
            "- NgÃ¢n sÃ¡ch nÃªn chuyá»ƒn dáº§n sang kÃªnh cÃ³ hiá»‡u quáº£ tá»‘t nháº¥t trÆ°á»›c khi tÄƒng tá»•ng chi tiÃªu.\n"
            "- TÃ­n hiá»‡u thá»‹ trÆ°á»ng hiá»‡n táº¡i á»§ng há»™ thÃ´ng Ä‘iá»‡p xoay quanh AI vÃ  giÃ¡ trá»‹ camera náº¿u evidence web Ä‘á»§ máº¡nh."
        )
        return self._complete(
            "Insight Synthesizer Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                f"{CONCISE_RESPONSE_CONSTRAINT} "
                "Báº¡n tá»•ng há»£p dá»¯ liá»‡u cÆ¡ sá»Ÿ vÃ  research thá»‹ trÆ°á»ng thÃ nh káº¿t luáº­n chiáº¿n lÆ°á»£c. "
                "Tráº£ vá» Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng, Æ°u tiÃªn quyáº¿t Ä‘á»‹nh cÃ³ thá»ƒ hÃ nh Ä‘á»™ng ngay."
            ),
            (
                f"Metrics: {metrics}\n"
                f"TÃ³m táº¯t Data Analyst: {data_summary}\n"
                f"TÃ³m táº¯t Market Research: {market_summary}\n"
                f"TÃ³m táº¯t Campaign Performance: {campaign_summary}\n"
                f"TÃ³m táº¯t Product Strategy: {product_summary}\n"
                "HÃ£y táº¡o Ä‘Ãºng 3 gáº¡ch Ä‘áº§u dÃ²ng chiáº¿n lÆ°á»£c báº±ng tiáº¿ng Viá»‡t."
            ),
            fallback,
            routed_context=routed_context,
        )

    def build_recommendations(self, metrics: dict[str, Any]) -> list[Recommendation]:
        best_campaign = metrics["best_campaign"] or {}
        return [
            Recommendation(
                campaign_name="AI Growth Sprint",
                target_audience="NhÃ³m khÃ¡ch hÃ ng Millennials hiá»‡u suáº¥t cao vÃ  Gen Z cáº­n cao cáº¥p",
                product_focus=metrics["best_selling_product"]["name"],
                channel=best_campaign.get("channel", "TikTok"),
                budget_suggestion=f"Chuyá»ƒn 15-20% ngÃ¢n sÃ¡ch sang {best_campaign.get('channel', 'kÃªnh cÃ³ ROI cao nháº¥t hiá»‡n táº¡i')}",
                kpi_target=f"ROAS > {max((metrics['ROAS'] or 0) * 1.1, 1):.2f}x vÃ  tá»· lá»‡ chuyá»ƒn Ä‘á»•i > {max((metrics['conversion_rate'] or 0) * 1.05, 0):.2%}",
                expected_impact="TÄƒng má»©c táº­p trung doanh thu vÃ o SKU máº¡nh nháº¥t vÃ  cÃ³ thá»ƒ cáº£i thiá»‡n doanh thu phÃ¢n bá»• thÃªm khoáº£ng 8-12% náº¿u hiá»‡u quáº£ kÃªnh Ä‘Æ°á»£c giá»¯ vá»¯ng.",
                rationale="SKU bÃ¡n tá»‘t nháº¥t Ä‘Ã£ cÃ³ Ä‘Ã  nhu cáº§u rÃµ rá»‡t, nÃªn ngÃ¢n sÃ¡ch nÃªn khuáº¿ch Ä‘áº¡i tÃ i sáº£n Ä‘ang cÃ³ lá»±c kÃ©o thá»±c táº¿.",
                risk="Náº¿u tá»“n kho hoáº·c má»©c Ä‘á»™ bÃ£o hÃ²a sÃ¡ng táº¡o Ä‘Ã£ cao, pháº§n ngÃ¢n sÃ¡ch tÄƒng thÃªm cÃ³ thá»ƒ cháº¡m ngÆ°á»¡ng lá»£i suáº¥t giáº£m dáº§n.",
                confidence_level="Trung bÃ¬nh cao",
                action_items=[
                    "LÃ m má»›i bá»™ creative xoay quanh lá»£i Ã­ch AI vÃ  báº±ng chá»©ng tráº£i nghiá»‡m camera.",
                    "Dá»‹ch chuyá»ƒn ngÃ¢n sÃ¡ch theo nhá»‹p tuáº§n thay vÃ¬ tÄƒng máº¡nh trong má»™t láº§n.",
                    "Kiá»ƒm tra Ä‘á»™ phá»§ tá»“n kho trÆ°á»›c khi má»Ÿ rá»™ng kÃªnh Ä‘ang tháº¯ng.",
                ],
            ),
            Recommendation(
                campaign_name="Recovery Sprint",
                target_audience="NhÃ³m khÃ¡ch hÃ ng nháº¡y cáº£m giÃ¡ á»Ÿ cÃ¡c phÃ¢n khÃºc Ä‘ang dÆ°á»›i chuáº©n",
                product_focus=metrics["worst_selling_product"]["name"],
                channel="Meta káº¿t há»£p retargeting tÃ¬m kiáº¿m",
                budget_suggestion="DÃ¹ng ngÃ¢n sÃ¡ch thá»­ nghiá»‡m gá»n vá»›i Æ°u Ä‘Ã£i bundle hoáº·c tráº£ gÃ³p",
                kpi_target="TÄƒng Ã­t nháº¥t 15% sá»‘ lÆ°á»£ng bÃ¡n mÃ  khÃ´ng Ä‘á»ƒ CPA vÆ°á»£t quÃ¡ má»©c blended hiá»‡n táº¡i",
                expected_impact="GiÃºp xÃ¡c Ä‘á»‹nh nhanh liá»‡u SKU yáº¿u nháº¥t cÃ³ thá»ƒ phá»¥c há»“i nhá» thay Ä‘á»•i Æ°u Ä‘Ã£i vÃ  thÃ´ng Ä‘iá»‡p trÆ°á»›c khi cam káº¿t ngÃ¢n sÃ¡ch lá»›n hÆ¡n.",
                rationale="SKU yáº¿u nháº¥t cáº§n má»™t bÃ i test táº­p trung thay vÃ¬ phá»§ rá»™ng ngÃ¢n sÃ¡ch, nháº±m kiá»ƒm tra rÃµ váº¥n Ä‘á» náº±m á»Ÿ Æ°u Ä‘Ã£i, thÃ´ng Ä‘iá»‡p hay tá»‡p khÃ¡ch hÃ ng.",
                risk="Náº¿u product-market fit Ä‘ang yáº¿u vá» cáº¥u trÃºc, ngay cáº£ thá»­ nghiá»‡m cÃ³ kiá»ƒm soÃ¡t cÅ©ng khÃ³ kÃ©o láº¡i nhu cáº§u.",
                confidence_level="Trung bÃ¬nh",
                action_items=[
                    "Khá»Ÿi cháº¡y test bundle hoáº·c tráº£ gÃ³p giá»›i háº¡n cho SKU yáº¿u nháº¥t.",
                    "So sÃ¡nh chuyá»ƒn Ä‘á»•i theo tá»«ng nhÃ³m Ä‘á»‘i tÆ°á»£ng trÆ°á»›c khi má»Ÿ rá»™ng ngÃ¢n sÃ¡ch.",
                    "Dá»«ng thá»­ nghiá»‡m sá»›m náº¿u CPA vÆ°á»£t quÃ¡ má»©c blended hiá»‡n táº¡i.",
                ],
            ),
            Recommendation(
                campaign_name="Retention Loop",
                target_audience="KhÃ¡ch truy cáº­p cÃ³ Ã½ Ä‘á»‹nh cao vÃ  nhÃ³m ngÆ°á»i dÃ¹ng sáº¯p nÃ¢ng cáº¥p thiáº¿t bá»‹",
                product_focus=metrics["best_selling_product"]["name"],
                channel="CRM káº¿t há»£p Paid Retargeting",
                budget_suggestion="Giá»¯ láº¡i 8-12% ngÃ¢n sÃ¡ch cho retargeting vÃ  chuá»—i CRM há»— trá»£ chuyá»ƒn Ä‘á»•i",
                kpi_target=f"NÃ¢ng tá»· lá»‡ chuyá»ƒn Ä‘á»•i lÃªn Ã­t nháº¥t {max((metrics['conversion_rate'] or 0) * 1.08, 0):.2%} Ä‘á»“ng thá»i giá»¯ ROAS blended trÃªn {max((metrics['ROAS'] or 0) * 0.95, 1):.2f}x",
                expected_impact="Táº­n dá»¥ng tá»‘t hÆ¡n nhu cáº§u hiá»‡n há»¯u trÆ°á»›c khi pháº£i má»Ÿ rá»™ng thÃªm chi tiÃªu vÃ o Ä‘áº§u phá»…u láº¡nh.",
                rationale="Dá»¯ liá»‡u hiá»‡n táº¡i cho tháº¥y SKU chá»§ lá»±c cÃ³ tá»‘c Ä‘á»™ bÃ¡n tá»‘t, nÃªn giá»¯ chÃ¢n vÃ  remarketing cÃ³ thá»ƒ thÆ°Æ¡ng máº¡i hÃ³a nhu cáº§u áº¥m hiá»‡u quáº£ hÆ¡n cold acquisition.",
                risk="Náº¿u quy mÃ´ tá»‡p ngÆ°á»i dÃ¹ng áº¥m cÃ²n nhá» hoáº·c Ä‘Ã£ bÃ£o hÃ²a, má»©c tÄƒng chuyá»ƒn Ä‘á»•i thÃªm sáº½ nhanh chÃ³ng chá»¯ng láº¡i.",
                confidence_level="Trung bÃ¬nh cao",
                action_items=[
                    "Táº¡o tá»‡p retargeting 7 ngÃ y cho lÆ°á»£t xem SKU chá»§ lá»±c.",
                    "Káº¿t há»£p retargeting vá»›i thÃ´ng Ä‘iá»‡p kháº©n trÆ°Æ¡ng hoáº·c trade-in.",
                    "Äo assisted conversion tÃ¡ch biá»‡t vá»›i nhÃ³m prospecting.",
                ],
            ),
        ]

