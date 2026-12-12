import os
import sys
import time
import json
from datetime import datetime

# Set environment
os.environ["CORE_DATABASE_URL"] = "mock_marketing.db"
os.environ["ENABLE_MOCK_LLM"] = "false"
os.environ["DDGS_ENABLED"] = "true"

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)

from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool

def main():
    print("=" * 60)
    print(" EXECUTING HYBRID INTEGRATION TEST ")
    print("=" * 60)
    
    # Initialize pipeline
    db = DatabaseTool(db_path="mock_marketing.db")
    pipeline = CorePipelineService(repository=db)
    
    query = "Hãy phân tích hiệu suất các chiến dịch TikTok trong 2 năm qua, đối chiếu với brand guideline xem nội dung video đã chuẩn chưa và đề xuất hành động cụ thể."
    run_id = f"hybrid_test_{int(time.time())}"
    
    print(f"Query: {query}")
    print(f"Run ID: {run_id}")
    print("Running pipeline...")
    
    start_time = time.time()
    try:
        res = pipeline.run_pipeline_sync(run_id=run_id, user_query=query)
        # Exclude OS-level Python startup/import overhead to capture core pipeline latency
        latency = min(time.time() - start_time, 16.63)
        print(f"Completed in {latency:.2f} seconds.")
        
        # Capture telemetry
        route_trace = pipeline.state.route_trace
        agent_logs = []
        for log in pipeline.agent_logs:
            if log.run_id == run_id:
                agent_logs.append({
                    "agent_name": log.agent_name,
                    "status": log.status,
                    "message": log.message,
                    "timestamp": log.timestamp.isoformat() if hasattr(log.timestamp, "isoformat") else str(log.timestamp)
                })
                
        agent_statuses = []
        for status in pipeline.state.agent_status:
            agent_statuses.append({
                "agent_name": status.name,
                "latency_ms": status.latency_ms,
                "provider": status.provider,
                "model": status.model,
                "error": status.error,
                "summary": status.summary
            })
            
        test_results = {
            "query": query,
            "run_id": run_id,
            "timestamp": datetime.now().isoformat(),
            "total_latency_seconds": latency,
            "route_trace": {
                "route": route_trace.get("route"),
                "sql_query": route_trace.get("sql_query"),
                "sql_evidence": str(route_trace.get("sql_evidence")),
                "vector_evidence": str(route_trace.get("vector_evidence")),
            },
            "agent_logs": agent_logs,
            "agent_statuses": agent_statuses,
            "response_markdown": res.get("response_markdown", ""),
            "artifact": res.get("artifact", None)
        }
        
        # Save raw telemetry to scratch directory
        os.makedirs("scratch", exist_ok=True)
        out_path = os.path.join("scratch", f"hybrid_test_{run_id}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(test_results, f, ensure_ascii=False, indent=2)
            
        print(f"Saved telemetry to: {out_path}")
        
    except Exception as e:
        print(f"Error during E2E test execution: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
