from __future__ import annotations

from typing import Any

from src.core.schemas import Recommendation


def format_currency(value: float | int | None) -> str:
    if value is None:
        return "Không khả dụng"
    return f"{value:,.0f} VND"


class ReportExportTool:
    REQUIRED_SECTIONS = [
        "## 1. Tóm tắt điều hành",
        "## 2. Nguồn dữ liệu",
        "## 3. Tổng quan hiệu quả chiến dịch",
        "## 4. Phân tích hiệu quả sản phẩm",
        "## 5. Tín hiệu thị trường và công nghệ",
        "## 6. Diễn giải các biểu đồ chính",
        "## 7. Insight chiến lược",
        "## 8. Chiến dịch đề xuất",
        "## 9. Kế hoạch trọng tâm sản phẩm",
        "## 10. Rủi ro và giới hạn",
        "## 11. Hành động tiếp theo",
    ]

    def report_meets_contract(self, report_markdown: str) -> bool:
        required_markers = self.REQUIRED_SECTIONS + [
            "### SWOT",
            "- Mức độ tin cậy:",
            "- Tác động kỳ vọng:",
            "- Hạng mục triển khai:",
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
            "## 8. Chiến dịch đề xuất",
            "### <Tên chiến dịch 1>",
            "- Tệp mục tiêu: ...",
            "- Trọng tâm sản phẩm: ...",
            "- Kênh triển khai: ...",
            "- Gợi ý ngân sách: ...",
            "- KPI mục tiêu: ...",
            "- Tác động kỳ vọng: ...",
            "- Luận điểm chiến lược: ...",
            "- Rủi ro chính: ...",
            "- Mức độ tin cậy: ...",
            "- Hạng mục triển khai:",
            "  - ...",
            "### <Tên chiến dịch 2>",
            "- Tệp mục tiêu: ...",
            "- Trọng tâm sản phẩm: ...",
            "- Kênh triển khai: ...",
            "- Gợi ý ngân sách: ...",
            "- KPI mục tiêu: ...",
            "- Tác động kỳ vọng: ...",
            "- Luận điểm chiến lược: ...",
            "- Rủi ro chính: ...",
            "- Mức độ tin cậy: ...",
            "- Hạng mục triển khai:",
            "  - ...",
            "### <Tên chiến dịch 3>",
            "- Tệp mục tiêu: ...",
            "- Trọng tâm sản phẩm: ...",
            "- Kênh triển khai: ...",
            "- Gợi ý ngân sách: ...",
            "- KPI mục tiêu: ...",
            "- Tác động kỳ vọng: ...",
            "- Luận điểm chiến lược: ...",
            "- Rủi ro chính: ...",
            "- Mức độ tin cậy: ...",
            "- Hạng mục triển khai:",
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
            "- Mức độ tin cậy: ...",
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
            "Các tín hiệu thị trường gần đây liên tục nhấn mạnh lợi ích AI và khác biệt hóa camera trong phân khúc smartphone."
            if search_results
            else "Cơ hội thị trường từ nguồn bên ngoài đang có độ tin cậy thấp vì lượt chạy này không lấy được evidence web trực tiếp."
        )
        return [
            f"- Strengths: {best_product} đang dẫn đầu doanh số, đồng thời {best_campaign.get('campaign_name', 'chiến dịch mạnh nhất hiện tại')} đang đạt chuẩn về hiệu quả ROI (proxy).",
            f"- Weaknesses: {weakest_product} là SKU yếu nhất theo sản lượng; các chỉ số CTR và CPC hiện chưa có trong schema dữ liệu.",
            f"- Opportunities: {opportunities}",
            "- Threats: Biến động nguồn tìm kiếm, thiếu telemetry paid-media chi tiết và nguy cơ creative fatigue có thể làm giảm độ chắc chắn khi mở rộng ngân sách.",
        ]

    def _build_confidence_level(self, search_results: list[dict[str, Any]], metrics: dict[str, Any]) -> str:
        if not search_results:
            return "Trung bình thấp - KPI nội bộ đủ mạnh nhưng thiếu evidence thị trường bên ngoài trong lượt chạy này."
        if metrics.get("CTR") is None or metrics.get("CPC") is None:
            return "Trung bình - KPI thương mại là dữ liệu tất định nhưng chưa có chỉ số click-level như CTR và CPC trong schema."
        return "Cao - Có đầy đủ KPI tất định và tín hiệu thị trường bên ngoài."

    def _build_market_signal_lines(self, search_results: list[dict[str, Any]], agent_outputs: dict[str, str]) -> list[str]:
        if not search_results:
            return [
                "- Lượt chạy này chưa truy xuất được kết quả DDGS trực tiếp, nên evidence thị trường bên ngoài còn hạn chế.",
                "- Trong bối cảnh này, nên dùng xu hướng KPI nội bộ làm đầu vào quyết định chính.",
                "- Nên chạy lại pipeline khi kết nối web search ổn định trước khi điều chỉnh ngân sách lớn theo xu hướng thị trường.",
            ]

        lines = []
        for item in search_results[:3]:
            snippet = item.get("snippet", "").strip()
            if len(snippet) > 220:
                snippet = snippet[:217].rstrip() + "..."
            title = item.get("title", "Nguồn chưa đặt tên").strip()
            lines.append(f"- {title}: {snippet} ({item.get('url', '').strip()})")

        agent_summary = (agent_outputs.get("Market Research Agent") or "").strip()
        if agent_summary:
            lines.append(f"- Tổng hợp phân tích thị trường: {agent_summary.splitlines()[0].lstrip('*- ').strip()}")
        creative_summary = (agent_outputs.get("Creative Researcher Agent") or "").strip()
        if creative_summary:
            lines.append(f"- Định hướng sáng tạo marketing: {creative_summary.splitlines()[0].lstrip('*- ').strip()}")
        return lines

    def _build_executive_summary(self, metrics: dict[str, Any], recommendations: list[Recommendation]) -> list[str]:
        lead = recommendations[0] if recommendations else None
        return [
            f"- Doanh thu đạt {format_currency(metrics['revenue'])} từ {metrics['units_sold']:,} sản phẩm (ASP: {format_currency(metrics.get('ASP'))}), với ROI proxy {(metrics['ROI'] or 0):.2f}x và ROAS proxy {(metrics['ROAS'] or 0):.2f}x.",
            f"- {metrics['best_selling_product']['name']} là SKU chủ lực rõ ràng nhất, trong khi {metrics['worst_selling_product']['name']} cần được ưu tiên xử lý để giảm thất thoát tăng trưởng.",
            f"- Ưu tiên thương mại ngay: {lead.campaign_name} qua kênh {lead.channel}." if lead else "- Ưu tiên thương mại ngay: tăng cường cặp kênh và SKU đang có hiệu quả tốt nhất.",
        ]

    def _build_campaign_overview(self, metrics: dict[str, Any]) -> list[str]:
        best = metrics["best_campaign"] or {}
        worst = metrics["worst_campaign"] or {}
        return [
            f"- Chiến dịch mạnh nhất: {best.get('campaign_name', 'N/A')} trên kênh {best.get('channel', 'N/A')} với ROI (proxy) {best.get('roi', 0):.2f} và điểm hiệu quả {best.get('campaign_success_score', 0)}.",
            f"- Chiến dịch yếu nhất: {worst.get('campaign_name', 'N/A')} trên kênh {worst.get('channel', 'N/A')} với ROI (proxy) {worst.get('roi', 0):.2f} và điểm hiệu quả {worst.get('campaign_success_score', 0)}.",
            "- Nên ưu tiên chuyển ngân sách sang các kênh có chuyển đổi tốt hơn trước khi gia tăng tổng chi tiêu.",
        ]

    def _build_product_analysis(self, metrics: dict[str, Any]) -> list[str]:
        top_products = list(metrics["product_units"].items())[:3]
        leaders = ", ".join(f"{name} ({units} sản phẩm)" for name, units in top_products)
        return [
            f"- Nhóm sản phẩm dẫn đầu hiện tại: {leaders}.",
            f"- SKU chủ lực: {metrics['best_selling_product']['name']}; SKU cần phục hồi: {metrics['worst_selling_product']['name']}.",
            f"- Hướng ưu tiên danh mục: {metrics['product_focus_recommendation']}",
        ]

    def _build_chart_interpretation(self, metrics: dict[str, Any]) -> list[str]:
        avg_selling_price = metrics.get("ASP")
        profit_proxy = metrics.get("revenue_minus_budget_proxy", metrics.get("profit"))
        conv_reach = metrics.get("conversion_to_reach_ratio", metrics.get("conversion_rate"))
        return [
            f"- Mức độ tập trung doanh thu đang ở trạng thái tích cực với tổng doanh thu {format_currency(metrics['revenue'])} và lợi nhuận proxy (doanh thu trừ ngân sách, chưa tính COGS) {format_currency(profit_proxy)}.",
            f"- Tỷ lệ chuyển đổi trên reach (conversions / reach) hiện là {(conv_reach or 0):.2%}; giá bán trung bình (ASP) đạt {format_currency(avg_selling_price)}.",
            f"- Điểm hiệu quả chiến dịch trung bình là {metrics['campaign_success_score']['average']}, cho thấy nên mở rộng có chọn lọc thay vì tăng chi tiêu đại trà.",
        ]

    def _build_strategic_insights(self, metrics: dict[str, Any], search_results: list[dict[str, Any]], recommendations: list[Recommendation]) -> list[str]:
        message_theme = "AI và khác biệt hóa camera" if search_results else "hiệu quả SKU chủ lực và kỷ luật chuyển đổi"
        lead = recommendations[0] if recommendations else None
        return [
            f"- Tăng trưởng nên xoay quanh {metrics['best_selling_product']['name']} vì đây là SKU đang dẫn dắt nhu cầu rõ ràng nhất mà chưa cần tăng chi tiêu toàn danh mục.",
            f"- Chủ đề thông điệp có lực nhất hiện tại là {message_theme}, dựa trên tín hiệu thị trường và hiệu quả sản phẩm.",
            f"- Hành động ngắn hạn có độ chắc chắn cao nhất: {lead.campaign_name}." if lead else "- Hành động ngắn hạn có độ chắc chắn cao nhất: củng cố cặp kênh và SKU đang dẫn đầu.",
        ]

    def _build_product_focus_plan(self, metrics: dict[str, Any], recommendations: list[Recommendation]) -> list[str]:
        lines = [
            f"- Đẩy mạnh {metrics['best_selling_product']['name']} như SKU chủ lực trên các kênh có hiệu quả cao nhất.",
            f"- Kiểm soát rủi ro suy giảm của {metrics['worst_selling_product']['name']} bằng thử nghiệm ưu đãi và audience test có giới hạn.",
        ]
        if len(recommendations) >= 2:
            lines.append(f"- Trình tự triển khai nên bắt đầu với {recommendations[0].campaign_name}, sau đó đến {recommendations[1].campaign_name}.")
        elif recommendations:
            lines.append(f"- Ưu tiên triển khai đầu tiên: {recommendations[0].campaign_name}.")
        return lines

    @staticmethod
    def _collect_structured_caveat_lines(structured_outputs: dict[str, dict[str, Any]] | None) -> list[str]:
        if not structured_outputs:
            return []
        seen: set[str] = set()
        notes: list[str] = []
        for payload in structured_outputs.values():
            if not isinstance(payload, dict):
                continue
            for field in ("assumptions", "missing_information"):
                values = payload.get(field) or []
                if isinstance(values, list):
                    for item in values:
                        text = str(item).strip()
                        if text and text not in seen:
                            seen.add(text)
                            notes.append(text)
        if not notes:
            return []
        return [f"- Ghi chú giả định & dữ liệu thiếu từ phân tích có cấu trúc: {'; '.join(notes[:6])}."]

    def build_report(
        self,
        run_id: str,
        metrics: dict[str, Any],
        agent_outputs: dict[str, str],
        search_results: list[dict[str, Any]],
        recommendations: list[Recommendation],
        structured_outputs: dict[str, dict[str, Any]] | None = None,
        citations: list[dict[str, Any]] | None = None,
        abstention: dict[str, Any] | None = None,
    ) -> str:
        lines = [
            "# AI Marketing Intelligence Report",
            "",
            "## 1. Tóm tắt điều hành",
            *self._build_executive_summary(metrics, recommendations),
            "",
            "## 2. Nguồn dữ liệu",
            "- Cơ sở dữ liệu SQLite marketing: sales, marketing_campaigns, social_sentiment, competitor_products, sales_performance",
            f"- Mã lượt chạy pipeline: `{run_id}`",
            f"- Số kết quả DDGS thu được: {len(search_results)}",
            "",
            "## 3. Tổng quan hiệu quả chiến dịch",
            *self._build_campaign_overview(metrics),
            "",
            "## 4. Phân tích hiệu quả sản phẩm",
            *self._build_product_analysis(metrics),
            "",
            "## 5. Tín hiệu thị trường và công nghệ",
            *self._build_market_signal_lines(search_results, agent_outputs),
            "",
            "## 6. Diễn giải các biểu đồ chính",
            *self._build_chart_interpretation(metrics),
            "",
            "## 7. Insight chiến lược",
            *self._build_strategic_insights(metrics, search_results, recommendations),
            "",
            "### SWOT",
            *self._build_swot(metrics, search_results),
            "",
            f"- Mức độ tin cậy: {self._build_confidence_level(search_results, metrics)}",
            "",
            "## 8. Chiến dịch đề xuất",
        ]

        for recommendation in recommendations:
            lines.extend(
                [
                    f"### {recommendation.campaign_name}",
                    f"- Tệp mục tiêu: {recommendation.target_audience}",
                    f"- Trọng tâm sản phẩm: {recommendation.product_focus}",
                    f"- Kênh triển khai: {recommendation.channel}",
                    f"- Gợi ý ngân sách: {recommendation.budget_suggestion}",
                    f"- KPI mục tiêu: {recommendation.kpi_target}",
                    f"- Tác động kỳ vọng: {recommendation.expected_impact}",
                    f"- Luận điểm chiến lược: {recommendation.rationale}",
                    f"- Rủi ro chính: {recommendation.risk}",
                    f"- Mức độ tin cậy: {recommendation.confidence_level}",
                    "- Hạng mục triển khai:",
                ]
            )
            lines.extend([f"  - {item}" for item in recommendation.action_items])
            lines.append("")

        lines.extend(
            [
                "## 9. Kế hoạch trọng tâm sản phẩm",
                *self._build_product_focus_plan(metrics, recommendations),
                "",
                "## 10. Rủi ro và giới hạn",
                "- Chỉ số CTR, CPC, AOV (thiếu order_id), lợi nhuận ròng/ROI thực tế (thiếu giá vốn COGS) và CPA thực tế hiện chưa khả dụng trong schema.",
                f"- Chỉ số lợi nhuận/ROI đang hiển thị là proxy (doanh thu trừ ngân sách chiến dịch {format_currency(metrics['total_marketing_spend'])}, chưa trừ giá vốn COGS).",
                "- Tỷ lệ chuyển đổi được tính theo conversions / cumulative reach trong vòng đời chiến dịch (khác với click CVR hoặc session CVR).",
                "- Market research phụ thuộc vào DDGS nên có thể thiếu tín hiệu nếu nhà cung cấp bị giới hạn hoặc mạng không ổn định.",
                *self._collect_structured_caveat_lines(structured_outputs),
                "",
                "## 11. Hành động tiếp theo",
                "1. Xác nhận tồn kho và năng lực sáng tạo trước khi dịch chuyển ngân sách sang đề xuất SKU chủ lực.",
                "2. Bổ sung trường click và impression vào schema chiến dịch để nâng CTR và CPC thành chỉ số hạng nhất.",
                "3. Chạy lại pipeline sau đợt dữ liệu paid-media và sales tiếp theo để xác nhận liệu vị trí dẫn đầu ROI (proxy) có còn được duy trì hay không.",
            ]
        )

        if search_results:
            lines.extend(["", "### Ghi chú nguồn DDGS"])
            for item in search_results[:5]:
                lines.append(f"- [{item['title']}]({item['url']}) - truy xuất lúc {item['retrieved_at']}")

        if citations or abstention:
            lines.extend(["", "## Verified Evidence & Citations"])
            if abstention:
                lines.append(
                    f"- Abstention Status: `{abstention.get('status', 'UNKNOWN')}` "
                    f"(can_answer={abstention.get('can_answer')}, hybrid_sql_preserved={abstention.get('hybrid_sql_preserved', False)})"
                )
                for miss in (abstention.get("missing_information") or [])[:5]:
                    lines.append(f"- Knowledge Gap: {miss}")
            for cit in (citations or [])[:12]:
                lines.append(
                    f"- [{cit.get('citation_id')}] {cit.get('source_title') or cit.get('source_id')} "
                    f"(source=`{cit.get('source_id')}`, type=`{cit.get('source_type')}`, status=`{cit.get('verification_status')}`)"
                )

        return "\n".join(lines)
