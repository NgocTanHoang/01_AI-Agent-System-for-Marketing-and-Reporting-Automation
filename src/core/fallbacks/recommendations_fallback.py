from typing import Any
from src.core.schemas import Recommendation


def get_recommendations_fallback(metrics: dict[str, Any]) -> list[Recommendation]:
    """Generate deterministic recommendations fallback list."""
    best_campaign = metrics.get("best_campaign") or {}
    best_channel = best_campaign.get("channel", "kênh có ROI cao nhất hiện tại")
    return [
        Recommendation(
            campaign_name="Chiến dịch Tăng trưởng Chủ lực (AI Growth Sprint)",
            target_audience="Nhóm khách hàng có ý định mua cao (Millennials & Gen Z cận cao cấp)",
            product_focus=metrics["best_selling_product"]["name"],
            channel=best_campaign.get("channel", "TikTok"),
            budget_suggestion=f"Tái phân bổ 15–20% ngân sách sang kênh {best_channel}",
            kpi_target=f"ROAS > {max((metrics['ROAS'] or 0) * 1.1, 1):.2f}x và tỷ lệ chuyển đổi > {max((metrics['conversion_rate'] or 0) * 1.05, 0):.2%}",
            expected_impact="Gia tăng tỷ trọng doanh thu cho SKU chủ lực và kỳ vọng nâng doanh thu phân bổ thêm 8–12% nếu giữ được hiệu quả kênh.",
            rationale="SKU bán chạy nhất đã chứng minh được sức hút nhu cầu thực tế, nên tập trung ngân sách khuếch đại dòng sản phẩm đang có hiệu suất tốt.",
            risk="Nếu tồn kho hoặc độ bão hòa nội dung sáng tạo bị giới hạn, ngân sách tăng thêm có thể nhanh chóng giảm hiệu suất biên.",
            confidence_level="Trung bình - Cao",
            action_items=[
                "Làm mới nội dung sáng tạo xoay quanh tính năng AI và lợi thế camera/trải nghiệm thực tế.",
                "Dịch chuyển ngân sách theo từng tuần thay vì tăng đột ngột một lần.",
                "Kiểm tra độ phủ tồn kho trước khi mở rộng ngân sách trên kênh dẫn đầu.",
            ],
        ),
        Recommendation(
            campaign_name="Chiến dịch Phục hồi SKU (Recovery Sprint)",
            target_audience="Nhóm khách hàng nhạy cảm về giá ở các phân khúc hiệu suất thấp",
            product_focus=metrics["worst_selling_product"]["name"],
            channel="Meta kết hợp retargeting theo tìm kiếm",
            budget_suggestion="Thử nghiệm ngân sách giới hạn kèm gói ưu đãi thu cũ đổi mới hoặc trả góp 0%",
            kpi_target="Tăng sản lượng bán tối thiểu 15% nhưng không để CPA vượt ngưỡng trung bình hiện tại",
            expected_impact="Kiểm chứng nhanh khả năng phục hồi của SKU yếu nhất thông qua điều chỉnh ưu đãi và thông điệp trước khi cam kết ngân sách lớn.",
            rationale="SKU yếu nhất cần một thử nghiệm kiểm soát chặt chẽ thay vì hỗ trợ ngân sách dàn trải, giúp tách bạch vấn đề nằm ở ưu đãi, thông điệp hay tệp khách hàng.",
            risk="Nếu mức độ phù hợp sản phẩm – thị trường (PMF) yếu về mặt cấu trúc, thử nghiệm ngắn hạn có thể chưa đủ để cải thiện hiệu suất.",
            confidence_level="Trung bình",
            action_items=[
                "Triển khai thử nghiệm gói bundle hoặc trả góp có kiểm soát cho SKU yếu nhất.",
                "So sánh tỷ lệ chuyển đổi theo từng phân khúc khách hàng trước khi tăng ngân sách.",
                "Dừng sớm thử nghiệm nếu CPA vượt ngưỡng trung bình toàn chuỗi.",
            ],
        ),
        Recommendation(
            campaign_name="Vòng lặp Giữ chân & Chuyển đổi (Retention Loop)",
            target_audience="Khách hàng có ý định mua cao và nhóm chuẩn bị nâng cấp máy",
            product_focus=metrics["best_selling_product"]["name"],
            channel="CRM kết hợp quảng cáo bám đuổi (Retargeting)",
            budget_suggestion="Dành 8–12% ngân sách cho bám đuổi và chăm sóc chuyển đổi qua CRM",
            kpi_target=f"Nâng tỷ lệ chuyển đổi tối thiểu lên {max((metrics['conversion_rate'] or 0) * 1.08, 0):.2%} đồng thời giữ ROAS trên {max((metrics['ROAS'] or 0) * 0.95, 1):.2f}x",
            expected_impact="Khai thác hiệu quả nhóm khách hàng đã có nhu cầu ấm trước khi mở rộng thêm chi phí tiếp cận khách hàng lạnh.",
            rationale="SKU dẫn đầu đang có tốc độ tiêu thụ tốt, vì vậy tối ưu bám đuổi và giữ chân sẽ mang lại chi phí chuyển đổi hiệu quả hơn.",
            risk="Nếu tệp khách hàng ấm quá nhỏ hoặc đã bão hòa, mức tăng chuyển đổi bổ sung sẽ sớm chạm trần.",
            confidence_level="Trung bình - Cao",
            action_items=[
                "Thiết lập tệp retargeting 7 ngày cho người dùng đã xem SKU chủ lực.",
                "Kết hợp thông điệp ưu đãi giới hạn thời gian hoặc thu cũ đổi mới.",
                "Đo lường tách bạch chuyển đổi hỗ trợ (assisted) so với chiến dịch tìm khách hàng mới.",
            ],
        ),
    ]
