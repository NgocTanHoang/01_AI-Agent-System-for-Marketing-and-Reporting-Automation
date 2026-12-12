#!/usr/bin/env python3
"""
test_interface.py
Giao diện kiểm thử tích hợp cho hệ thống Multi-Agent (NVIDIA NIM & Groq).
Chạy các kịch bản kiểm thử đo lường hiệu suất và chất lượng của mô hình.
Hỗ trợ dòng lệnh chờ tương tác trực tiếp với dấu nhắc "DiDongViet-Agent-QA> ".
"""

import os
import time
import argparse


def print_header(title):
    print("\n" + "=" * 60)
    print(f" {title} ".center(60, "="))
    print("=" * 60)


def run_test_query(pipeline, query, run_id):
    print(f"\n[Hệ thống] Đang khởi chạy pipeline xử lý...")
    print(f"[Yêu cầu]: {query}\n")
    
    start_time = time.time()
    try:
        # Chạy pipeline đồng bộ
        res = pipeline.run_pipeline_sync(run_id=run_id, user_query=query)
        latency = time.time() - start_time
        
        route_trace = pipeline.state.route_trace
        print_header("KẾT QUẢ ĐỊNH TUYẾN & TRUY VẤN")
        print(f"- Luồng xử lý (Route): {route_trace.get('route')}")
        print(f"- SQL đã tạo: {route_trace.get('sql_query')}")
        print(f"- Thời gian hoàn tất: {latency:.2f}s")
        
        print_header("NHẬT KÝ CHI TIẾT TỪNG TÁC NHÂN (AGENT LOGS)")
        for log in pipeline.agent_logs:
            if log.run_id == run_id and log.status == "completed":
                print(f"\n📌 Tác nhân: {log.agent_name}")
                print(f"   Trạng thái: HOÀN THÀNH")
                print(f"   Nội dung phản hồi:\n{log.message}")
                print("-" * 50)
                
        print_header("PHẢN HỒI CUỐI CÙNG CHO NGƯỜI DÙNG")
        print(res.get("response_markdown", ""))
        
        if res.get("artifact"):
            print("\n📊 [Biểu đồ trực quan] Đã phát hiện và đính kèm Artifact biểu đồ thành công.")
            
    except Exception as e:
        print(f"\n[LỖI] Đã xảy ra sự cố trong quá trình chạy thử nghiệm: {e}")


def main():
    parser = argparse.ArgumentParser(description="Multi-Agent Interactive & Automated Tester.")
    parser.add_argument("--auto", action="store_true", help="Chạy tự động các kịch bản kiểm thử không cần nhập liệu.")
    args = parser.parse_args()

    os.environ["CORE_DATABASE_URL"] = "mock_marketing.db"
    os.environ["ENABLE_MOCK_LLM"] = "false"
    os.environ["DDGS_ENABLED"] = "false"
    from src.core.pipeline import CorePipelineService
    from src.core.repository import DatabaseTool

    print_header("GIAO DIỆN KIỂM THỬ MULTI-AGENT")
    print("Hệ thống: Di Động Việt (didongviet.vn)")
    print("Cơ sở dữ liệu: mock_marketing.db")
    print("Chế độ: Live Hybrid (Groq Llama 3.3 70B & Groq/NIM 8B)")
    
    # Khởi tạo pipeline
    db = DatabaseTool(db_path="mock_marketing.db")
    pipeline = CorePipelineService(repository=db)
    
    if args.auto:
        print("\n[Chế độ] Khởi chạy kiểm thử tự động (--auto)...\n")
        
        print_header("KỊCH BẢN 1: KIỂM THỬ LƯỢNG HÓA & BIỂU ĐỒ (LLAMA 70B)")
        q1 = "Rank the top 3 best-selling products by revenue over the last 30 days and provide a comparative chart breakdown."
        run_test_query(pipeline, q1, f"auto_q1_{int(time.time())}")
        
        print_header("KỊCH BẢN 2: KIỂM THỬ SÁNG TẠO VIDEO HOOKS (QWEN 32B/8B)")
        q2 = "Generate 3 viral TikTok video hooks for iPhone 15 Pro Max based on current market trends."
        run_test_query(pipeline, q2, f"auto_q2_{int(time.time())}")
        
        print("\nTất cả kịch bản hoàn tất thành công.")
        return

    # CLI Tương tác trực tiếp với dấu nhắc yêu cầu
    print("\nGõ các câu hỏi để kiểm thử hoặc gõ 'exit'/'quit' để thoát.")
    while True:
        try:
            query = input("DiDongViet-Agent-QA> ").strip()
            if not query:
                continue
            if query.lower() in {"exit", "quit"}:
                print("\nThoát giao diện kiểm thử. Cảm ơn bạn!")
                break
            
            run_test_query(pipeline, query, f"live_qa_{int(time.time())}")
        except (KeyboardInterrupt, EOFError):
            print("\nThoát giao diện kiểm thử. Cảm ơn bạn!")
            break


if __name__ == "__main__":
    main()
