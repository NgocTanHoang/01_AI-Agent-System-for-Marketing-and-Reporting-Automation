from typing import Any


def get_product_strategy_fallback(metrics: dict[str, Any]) -> str:
    """Generate deterministic fallback text for the Product Strategy Agent."""
    return (
        f"- Đẩy mạnh {metrics['best_selling_product']['name']} làm sản phẩm chủ lực cho chu kỳ tăng trưởng tiếp theo.\n"
        f"- Cải thiện nhu cầu cho {metrics['worst_selling_product']['name']} thông qua điều chỉnh giá, gói ưu đãi kèm theo hoặc thử nghiệm trang đích trước khi mở rộng ngân sách.\n"
        "- Duy trì trọng tâm danh mục vào các sản phẩm đang tạo doanh thu ổn định trước khi phân bổ nguồn lực sang nhóm SKU có độ tin cậy thấp hơn."
    )
