# Hướng dẫn sử dụng

## Người dùng nghiệp vụ

1. Mở **AI Workspace** tại `/`. Đặt một câu hỏi nêu rõ chỉ số, phạm vi và thời gian. Ví dụ, hỏi “Doanh thu và ASP theo mẫu máy trong tháng 06/2026 là bao nhiêu?” hoặc “Tóm tắt guideline thương hiệu và gợi ý ba góc nội dung cho flagship”.
2. Để **Auto** khi chưa biết đường phân tích phù hợp. Dùng **Fast-track** cho KPI đơn giản, **Full Strategy** cho câu hỏi nhiều khía cạnh. Chọn **SQL Metrics** cho số liệu, **Knowledge** cho tài liệu, hoặc **Hybrid** khi cần cả hai.
3. Gửi câu hỏi. Mở **Kiểm chứng** hoặc **Xem tiến trình AI** để xem bằng chứng, nhật ký và trạng thái tác nhân. Khi phản hồi báo thiếu dữ liệu, kiểm tra chỉ số, nguồn và thời kỳ trước khi dùng kết quả. Citation có cấu trúc phụ thuộc bằng chứng RAG v2 có sẵn.
4. Dùng danh sách ở bên trái để mở lại hoặc ghim một phiên. Việc mở lại tải artifact đã lưu; bạn có thể bắt đầu phiên mới từ Workspace. [Workspace](../frontend/src/App.jsx) · [Lịch sử](../src/api/runs_routes.py)

### Đọc KPI và biểu đồ

Mở **Bảng điều hành KPI** tại `/dashboard/overview`. Các thẻ số dùng định dạng gọn và giữ giá trị đầy đủ trong tooltip. Kiểm tra tên thẻ và chú thích trước khi so sánh. Doanh thu, số máy và ASP tính trực tiếp từ dữ liệu. ROAS và ROI là proxy dựa trên ngân sách. Tỷ lệ chuyển đổi trong dashboard chia conversions cho reach. AOV, CTR hoặc CPC thiếu dữ liệu hiển thị N/A. Biểu đồ kênh, vùng, chiến dịch và sản phẩm nằm ngay trên Overview. Các URL Analytics/Research cũ chuyển về Overview. [Overview](../frontend/src/pages/Overview.jsx) · [Định nghĩa KPI](ARCHITECTURE.md#marketing-domain-intelligence)

### Xem, ghim và xuất báo cáo

1. Mở **Thư viện Báo cáo** tại `/dashboard/reports`.
2. Tìm theo tên hoặc mã rồi chọn báo cáo để xem trước. Bấm ghim để giữ báo cáo trong danh sách **Đã ghim**.
3. Dùng nút tải để xuất Markdown. Dùng nút in và chọn lưu PDF trong hộp thoại của trình duyệt nếu cần PDF. Xem bằng chứng hoặc thông báo thiếu dữ liệu nếu báo cáo có thông tin đó. [Thư viện báo cáo](../frontend/src/pages/Reports.jsx)

## Quản trị và kỹ sư AI

Từ Workspace, mở nút trạng thái **Quản trị** để vào Kho tri thức hoặc Cấu hình hệ thống. Trong dashboard, các trang này nằm dưới **Quản trị & Hệ thống**.

### Đưa tài liệu vào kho tri thức

1. Mở **Kho tri thức** tại `/dashboard/knowledge`. Chọn tệp TXT, MD, CSV, XLSX, DOCX hoặc YAML tối đa 10 MB và điền metadata mô tả nguồn.
2. Mở chi tiết nguồn để kiểm đoạn trích, trạng thái và nhật ký. Với nguồn hợp lệ, thực hiện **Gửi duyệt → Xác minh → Xuất bản**. Nguồn bị cách ly cần xử lý provenance theo quy trình của kho trước khi được dùng làm bằng chứng.
3. Dùng **Re-index** khi cần đồng bộ Chroma và BM25. Theo dõi trạng thái đồng bộ và thử truy vấn trên Workspace. Bản nháp và nguồn bị thu hồi không đủ điều kiện truy xuất như phiên bản đã xuất bản. [Trang Kho tri thức](../frontend/src/pages/Knowledge.jsx) · [Vòng đời tri thức](../src/rag/lifecycle.py)

### Chuyển chế độ và tùy chỉnh truy xuất

1. Mở **Cài đặt Hệ thống** tại `/dashboard/settings` và chờ lượt đang chạy hoàn tất.
2. Bật **Mock Mode** để dùng fallback tất định. Để dùng **Live Mode**, cấu hình khóa provider ở môi trường backend trước rồi bỏ chọn Mock. Trạng thái **Configured** chỉ kiểm tra khóa hiện diện. DDGS được cấu hình riêng.
3. Bật **RAG v2** khi đã xuất bản tri thức và có chỉ mục. Chọn **Hybrid**, **Dense** hoặc **BM25**, đặt **Top-K** từ 1 đến 20. Top-K là số kết quả tối đa được yêu cầu cho mỗi lần truy xuất v2. Các bộ lọc có thể trả ít hơn.
4. Chọn ngôn ngữ mặc định để điều khiển chỉ dẫn cho mô hình, cùng các tiêu đề phản hồi có hỗ trợ. Trích dẫn, mẫu tất định, giao diện và báo cáo dựng theo mẫu có thể giữ ngôn ngữ nguồn.
5. Lưu rồi thử một câu hỏi mới. Cài đặt áp dụng trong tiến trình hiện tại. Để có giá trị mặc định sau khởi động lại, cấu hình môi trường hoặc `config/pipeline.json`. [API settings](../src/api/settings_routes.py) · [Khởi tạo RAG v2](DEVELOPER_AND_DEPLOYMENT_GUIDE.md#chuẩn-bị-rag-v2)
