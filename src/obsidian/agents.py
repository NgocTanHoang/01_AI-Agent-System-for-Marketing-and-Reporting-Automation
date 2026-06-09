from __future__ import annotations

from typing import Any

from src.obsidian.llm import LLMResponse, ModelRouterTool
from src.obsidian.schemas import Recommendation


MARKETING_SYSTEM_CONSTRAINT = (
    "Bạn là một Chuyên gia phân tích dữ liệu Marketing cao cấp. "
    "Bạn chỉ được phép trả lời hoàn toàn bằng TIẾNG VIỆT, sử dụng thuật ngữ marketing chuyên nghiệp, "
    "giữ nguyên mọi giá trị số và đơn vị tiền tệ VND như đã cung cấp. "
    "Nếu dữ liệu hoặc evidence không đủ, phải nói rõ dữ liệu chưa đủ và tuyệt đối không tự bịa chỉ số."
)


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

    def _complete(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        fallback: str,
        routed_context: str = "",
    ) -> LLMResponse:
        if routed_context:
            user_prompt = f"{user_prompt}\n\nNgữ cảnh evidence đã truy xuất:\n{routed_context}"
        return self.router.complete(
            agent_name=agent_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            fallback_builder=lambda: fallback,
        )

    def run_data_analyst(self, metrics: dict[str, Any], routed_context: str = "") -> LLMResponse:
        fallback = (
            f"- Doanh thu đạt {metrics['revenue']:,.0f} VND từ {metrics['units_sold']:,} sản phẩm đã bán.\n"
            f"- ROAS hiện tại là {metrics['ROAS']:.2f}x và ROI là {metrics['ROI']:.2f}x trên ngân sách marketing.\n"
            f"- {metrics['best_selling_product']['name']} đang dẫn đầu doanh số, còn {metrics['worst_selling_product']['name']} là SKU cần ưu tiên cải thiện."
        )
        return self._complete(
            "Data Analyst Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                "Nhiệm vụ của bạn là diễn giải KPI tất định cho cấp quản lý marketing. "
                "Trả về đúng 3 gạch đầu dòng ngắn, không thêm tiêu đề."
            ),
            f"Tóm tắt bộ KPI sau thành đúng 3 gạch đầu dòng ngắn: {metrics}",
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
                "- Các thông điệp xoay quanh AI và khác biệt hóa trải nghiệm camera tiếp tục xuất hiện nổi bật trong tín hiệu thị trường gần đây.\n"
                "- Định vị phân khúc cao cấp vẫn khả thi nếu lợi ích sản phẩm được chứng minh rõ ràng trong thông điệp.\n"
                "- Áp lực cạnh tranh còn cao, vì vậy chất lượng thông điệp và sáng tạo vẫn quan trọng ngang với độ phủ tính năng."
            )
        else:
            references = "Không có kết quả tìm kiếm DDGS khả dụng trong lượt chạy này."
            fallback = (
                "- Hiện chưa có kết quả tìm kiếm thị trường trực tiếp từ DDGS trong lượt chạy này.\n"
                "- Vì thiếu evidence bên ngoài, cần ưu tiên đọc KPI nội bộ trước khi thay đổi ngân sách lớn.\n"
                "- Nên chạy lại khi truy xuất web hoạt động ổn định để xác thực xu hướng thị trường."
            )

        return self._complete(
            "Market Research Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                "Bạn chỉ được tóm tắt tín hiệu thị trường dựa trên nguồn đã cho. "
                "Trả về đúng 3 gạch đầu dòng ngắn; nếu evidence trống thì phải nói rõ chưa đủ căn cứ."
            ),
            f"Chủ đề: {topic}\nNguồn tìm kiếm:\n{references}\nHãy tạo đúng 3 gạch đầu dòng súc tích về tín hiệu thị trường.",
            fallback,
            routed_context=routed_context,
        )

    def run_campaign_performance(self, metrics: dict[str, Any], routed_context: str = "") -> LLMResponse:
        best = metrics["best_campaign"] or {}
        worst = metrics["worst_campaign"] or {}
        fallback = (
            f"- {best.get('campaign_name', 'Không có chiến dịch')} đang dẫn đầu với điểm hiệu quả {best.get('campaign_success_score', 0)} và ROI {best.get('roi', 0)}.\n"
            f"- {worst.get('campaign_name', 'Không có chiến dịch')} đang yếu nhất và cần kiểm soát chi tiêu chặt hơn.\n"
            "- Nên dồn ngân sách sang kênh có chuyển đổi tốt hơn trước khi mở rộng tổng ngân sách."
        )
        return self._complete(
            "Campaign Performance Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                "Bạn đánh giá hiệu quả chiến dịch bằng ROI, ROAS, chuyển đổi và chi phí. "
                "Trả về đúng 3 gạch đầu dòng ngắn, không thêm tiêu đề."
            ),
            f"Metrics: {metrics}\nHãy giải thích chiến dịch mạnh nhất và yếu nhất bằng đúng 3 gạch đầu dòng ngắn.",
            fallback,
            routed_context=routed_context,
        )

    def run_product_strategy(self, metrics: dict[str, Any], routed_context: str = "") -> LLMResponse:
        fallback = (
            f"- Tăng ưu tiên cho {metrics['best_selling_product']['name']} như SKU chủ lực của giai đoạn tới.\n"
            f"- Cần khắc phục nhu cầu của {metrics['worst_selling_product']['name']} bằng thử nghiệm giá, bundle hoặc landing page.\n"
            "- Nên giữ trọng tâm danh mục vào các sản phẩm mang doanh thu cao trước khi mở rộng thêm SKU."
        )
        return self._complete(
            "Product Strategy Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                "Bạn xác định ưu tiên sản phẩm từ dữ liệu bán hàng tất định. "
                "Trả về đúng 3 gạch đầu dòng ngắn, không thêm tiêu đề."
            ),
            f"Metrics: {metrics}\nHãy đề xuất ưu tiên sản phẩm và hướng xử lý bằng đúng 3 gạch đầu dòng ngắn.",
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
            f"- {metrics['best_selling_product']['name']} hiện là đòn bẩy tăng trưởng rõ ràng nhất trong danh mục.\n"
            "- Ngân sách nên chuyển dần sang kênh có hiệu quả tốt nhất trước khi tăng tổng chi tiêu.\n"
            "- Tín hiệu thị trường hiện tại ủng hộ thông điệp xoay quanh AI và giá trị camera nếu evidence web đủ mạnh."
        )
        return self._complete(
            "Insight Synthesizer Agent",
            (
                f"{MARKETING_SYSTEM_CONSTRAINT} "
                "Bạn tổng hợp dữ liệu cơ sở và research thị trường thành kết luận chiến lược. "
                "Trả về đúng 3 gạch đầu dòng, ưu tiên quyết định có thể hành động ngay."
            ),
            (
                f"Metrics: {metrics}\n"
                f"Tóm tắt Data Analyst: {data_summary}\n"
                f"Tóm tắt Market Research: {market_summary}\n"
                f"Tóm tắt Campaign Performance: {campaign_summary}\n"
                f"Tóm tắt Product Strategy: {product_summary}\n"
                "Hãy tạo đúng 3 gạch đầu dòng chiến lược bằng tiếng Việt."
            ),
            fallback,
            routed_context=routed_context,
        )

    def build_recommendations(self, metrics: dict[str, Any]) -> list[Recommendation]:
        best_campaign = metrics["best_campaign"] or {}
        return [
            Recommendation(
                campaign_name="Chiến dịch tăng tốc AI Obsidian",
                target_audience="Nhóm khách hàng Millennials hiệu suất cao và Gen Z cận cao cấp",
                product_focus=metrics["best_selling_product"]["name"],
                channel=best_campaign.get("channel", "TikTok"),
                budget_suggestion=f"Chuyển 15-20% ngân sách sang {best_campaign.get('channel', 'kênh có ROI cao nhất hiện tại')}",
                kpi_target=f"ROAS > {max((metrics['ROAS'] or 0) * 1.1, 1):.2f}x và tỷ lệ chuyển đổi > {max((metrics['conversion_rate'] or 0) * 1.05, 0):.2%}",
                expected_impact="Tăng mức tập trung doanh thu vào SKU mạnh nhất và có thể cải thiện doanh thu phân bổ thêm khoảng 8-12% nếu hiệu quả kênh được giữ vững.",
                rationale="SKU bán tốt nhất đã có đà nhu cầu rõ rệt, nên ngân sách nên khuếch đại tài sản đang có lực kéo thực tế.",
                risk="Nếu tồn kho hoặc mức độ bão hòa sáng tạo đã cao, phần ngân sách tăng thêm có thể chạm ngưỡng lợi suất giảm dần.",
                confidence_level="Trung bình cao",
                action_items=[
                    "Làm mới bộ creative xoay quanh lợi ích AI và bằng chứng trải nghiệm camera.",
                    "Dịch chuyển ngân sách theo nhịp tuần thay vì tăng mạnh trong một lần.",
                    "Kiểm tra độ phủ tồn kho trước khi mở rộng kênh đang thắng.",
                ],
            ),
            Recommendation(
                campaign_name="Kịch bản phục hồi Obsidian",
                target_audience="Nhóm khách hàng nhạy cảm giá ở các phân khúc đang dưới chuẩn",
                product_focus=metrics["worst_selling_product"]["name"],
                channel="Meta kết hợp retargeting tìm kiếm",
                budget_suggestion="Dùng ngân sách thử nghiệm gọn với ưu đãi bundle hoặc trả góp",
                kpi_target="Tăng ít nhất 15% số lượng bán mà không để CPA vượt quá mức blended hiện tại",
                expected_impact="Giúp xác định nhanh liệu SKU yếu nhất có thể phục hồi nhờ thay đổi ưu đãi và thông điệp trước khi cam kết ngân sách lớn hơn.",
                rationale="SKU yếu nhất cần một bài test tập trung thay vì phủ rộng ngân sách, nhằm kiểm tra rõ vấn đề nằm ở ưu đãi, thông điệp hay tệp khách hàng.",
                risk="Nếu product-market fit đang yếu về cấu trúc, ngay cả thử nghiệm có kiểm soát cũng khó kéo lại nhu cầu.",
                confidence_level="Trung bình",
                action_items=[
                    "Khởi chạy test bundle hoặc trả góp giới hạn cho SKU yếu nhất.",
                    "So sánh chuyển đổi theo từng nhóm đối tượng trước khi mở rộng ngân sách.",
                    "Dừng thử nghiệm sớm nếu CPA vượt quá mức blended hiện tại.",
                ],
            ),
            Recommendation(
                campaign_name="Vòng lặp giữ chân Obsidian",
                target_audience="Khách truy cập có ý định cao và nhóm người dùng sắp nâng cấp thiết bị",
                product_focus=metrics["best_selling_product"]["name"],
                channel="CRM kết hợp Paid Retargeting",
                budget_suggestion="Giữ lại 8-12% ngân sách cho retargeting và chuỗi CRM hỗ trợ chuyển đổi",
                kpi_target=f"Nâng tỷ lệ chuyển đổi lên ít nhất {max((metrics['conversion_rate'] or 0) * 1.08, 0):.2%} đồng thời giữ ROAS blended trên {max((metrics['ROAS'] or 0) * 0.95, 1):.2f}x",
                expected_impact="Tận dụng tốt hơn nhu cầu hiện hữu trước khi phải mở rộng thêm chi tiêu vào đầu phễu lạnh.",
                rationale="Dữ liệu hiện tại cho thấy SKU chủ lực có tốc độ bán tốt, nên giữ chân và remarketing có thể thương mại hóa nhu cầu ấm hiệu quả hơn cold acquisition.",
                risk="Nếu quy mô tệp người dùng ấm còn nhỏ hoặc đã bão hòa, mức tăng chuyển đổi thêm sẽ nhanh chóng chững lại.",
                confidence_level="Trung bình cao",
                action_items=[
                    "Tạo tệp retargeting 7 ngày cho lượt xem SKU chủ lực.",
                    "Kết hợp retargeting với thông điệp khẩn trương hoặc trade-in.",
                    "Đo assisted conversion tách biệt với nhóm prospecting.",
                ],
            ),
        ]
