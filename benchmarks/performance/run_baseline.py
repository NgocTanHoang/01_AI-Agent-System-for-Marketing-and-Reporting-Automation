from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
import tempfile
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

import app as app_mod
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.rag.processing import KnowledgeIngestionPipeline
from src.rag.schemas import RetrievalRequest
from src.rag.service import KnowledgeRAGService
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(p * len(ordered)) - 1))
    return round(ordered[idx], 2)


def _summary(values: list[float]) -> dict[str, float]:
    return {
        "count": len(values),
        "min_ms": round(min(values), 2) if values else 0.0,
        "p50_ms": _pct(values, 0.50),
        "p95_ms": _pct(values, 0.95),
        "max_ms": round(max(values), 2) if values else 0.0,
    }


def run_baseline() -> dict:
    os.environ["ENABLE_MOCK_LLM"] = "true"
    os.environ["DDGS_ENABLED"] = "false"

    orig_data_dir = app_mod.DATA_DIR
    orig_repo = app_mod.REPOSITORY
    orig_pipeline = app_mod.PIPELINE
    orig_rl = app_mod.RATE_LIMITER.enabled

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        db_path = tmp / "marketing.db"
        processed_dir = tmp / "processed"
        processed_dir.mkdir()
        chroma_dir = tmp / "chromadb"
        chroma_dir.mkdir()
        content_dir = tmp / "marketing_content"
        content_dir.mkdir()
        init_db(str(db_path))

        repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
        kb = BrandKnowledgeDB(db_path=str(chroma_dir), content_dir=str(content_dir), embedding_fn=SimpleHashEmbeddingFunction())
        svc = CorePipelineService(repository=repo, knowledge_db=kb, memory_db_path=tmp / "memory.db", rag_v2_enabled=True)

        app_mod.DATA_DIR = tmp
        app_mod.REPOSITORY = repo
        app_mod.PIPELINE = svc
        app_mod.RATE_LIMITER.enabled = False

        try:
            client = TestClient(app_mod.app)

            # Seed RAG v2 lifecycle store with 3 documents
            rag_svc = KnowledgeRAGService(
                lifecycle_db_path=tmp / "knowledge_lifecycle.db",
                chroma_db_path=chroma_dir,
                bm25_index_path=chroma_dir / "bm25_index_v2.json",
                embedding_fn=SimpleHashEmbeddingFunction(),
                knowledge_layer=svc.knowledge_layer,
            )
            ingestor = KnowledgeIngestionPipeline()
            for idx, (fname, text) in enumerate(
                [
                    ("brand.md", "# Brand Strategy\n\nNovaPhone X1 targets Gen Z in Vietnam with 120Hz AMOLED and 50MP camera."),
                    ("metrics.md", "# Metric Policy\n\nASP = revenue / units_sold is supported; AOV requires order_id and is unsupported."),
                    ("channels.md", "# Channel Playbook\n\nTikTok Ads and Facebook Ads drive top-of-funnel reach; Shopee drives conversions."),
                ]
            ):
                p = tmp / fname
                p.write_text(text, encoding="utf-8")
                norm = ingestor.normalize(ingestor.extract(p))
                cls_list = ingestor.classify(norm)
                chunks = ingestor.chunk_and_enrich(norm, cls_list, source_id=f"bench_src_{idx}")
                rag_svc.create_source(
                    source_id=f"bench_src_{idx}",
                    knowledge_id=f"bench.doc.{idx}",
                    title=fname,
                    knowledge_type="CONCEPT",
                    domain="brand_management",
                    category="benchmark",
                    source_ref=fname,
                    chunks=chunks,
                    actor="bench",
                    reason="seed",
                )
                rag_svc.submit_for_review(f"bench_src_{idx}", actor="bench", reason="r")
                rag_svc.verify_source(f"bench_src_{idx}", actor="bench", reason="v")
                rag_svc.publish_source(f"bench_src_{idx}", actor="bench", reason="p")
            rag_svc.rebuild_indexes()
            svc.retrieval_gateway._rag_service = rag_svc
            svc.retrieval_gateway._lifecycle_db_path = tmp / "knowledge_lifecycle.db"

            # 1. Pipeline durations (Fast-track vs Full 6-agent) + tracemalloc
            tracemalloc.start()
            t0 = time.perf_counter()
            fast_res = svc.run_pipeline_sync(
                user_query="Tong quan doanh thu theo khu vuc", analysis_mode="fast", data_source="sql",
            )
            fast_ms = round((time.perf_counter() - t0) * 1000, 2)

            t1 = time.perf_counter()
            full_res = svc.run_pipeline_sync(
                user_query="Phan tich chien luoc kenh marketing va san pham", analysis_mode="full", data_source="hybrid",
            )
            full_ms = round((time.perf_counter() - t1) * 1000, 2)
            full_agents = sum(agent.status == "completed" for agent in svc.state.agent_status)
            assert svc.state.route_trace["route"] == "hybrid" and full_agents == 6
            _, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            # 2. API Latency (10 requests each)
            api_latencies: dict[str, dict[str, float]] = {}
            for ep in ["/api/health", "/api/settings", "/api/runs", "/api/dashboard-data"]:
                times: list[float] = []
                for _ in range(10):
                    ts = time.perf_counter()
                    r = client.get(ep)
                    assert r.status_code == 200
                    times.append((time.perf_counter() - ts) * 1000)
                api_latencies[ep] = _summary(times)

            # 3. Hybrid Retrieval Latency (15 queries)
            queries = [
                "NovaPhone X1 Gen Z Vietnam",
                "ASP revenue units_sold formula",
                "TikTok Ads Shopee conversion",
                "AOV unsupported order_id",
                "brand positioning strategy",
            ] * 3
            ret_times: list[float] = []
            for q in queries:
                tr0 = time.perf_counter()
                rag_svc.query_grounded_with_trace(
                    RetrievalRequest(query=q, top_k=5, retrieval_mode="hybrid"),
                    rag_v2_enabled=True,
                )
                ret_times.append((time.perf_counter() - tr0) * 1000)

            # 4. Large File Ingestion (2000-row CSV + ~50KB Markdown)
            csv_path = tmp / "large_campaigns.csv"
            csv_lines = ["campaign_id,channel,region,revenue,units_sold"]
            for i in range(2000):
                csv_lines.append(f"CMP-{i:04d},TikTok Ads,South,{1000000 + i * 100},{10 + (i % 50)}")
            csv_path.write_text("\n".join(csv_lines), encoding="utf-8")

            md_path = tmp / "large_playbook.md"
            md_para = "## Section {i}\nNovaPhone X1 marketing strategy across Vietnam regions with verified metrics.\n\n"
            md_path.write_text("# Large Playbook\n\n" + "".join(md_para.format(i=i) for i in range(450)), encoding="utf-8")

            t_csv = time.perf_counter()
            raw_csv = ingestor.extract(csv_path)
            norm_csv = ingestor.normalize(raw_csv)
            cls_csv = ingestor.classify(norm_csv)
            chunks_csv = ingestor.chunk_and_enrich(norm_csv, cls_csv, source_id="large_csv")
            csv_ms = round((time.perf_counter() - t_csv) * 1000, 2)

            t_md = time.perf_counter()
            raw_md = ingestor.extract(md_path)
            norm_md = ingestor.normalize(raw_md)
            cls_md = ingestor.classify(norm_md)
            chunks_md = ingestor.chunk_and_enrich(norm_md, cls_md, source_id="large_md")
            md_ms = round((time.perf_counter() - t_md) * 1000, 2)

            report = {
                "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                "environment": {
                    "python": platform.python_version(),
                    "os": platform.platform(),
                    "mock_mode": True,
                },
                "api_latency_ms": api_latencies,
                "rag_v2_hybrid_retrieval_ms": _summary(ret_times),
                "pipeline_execution": {
                    "fast_track_ms": fast_ms,
                    "fast_track_status": fast_res["status"],
                    "full_6_agent_ms": full_ms,
                    "full_6_agent_status": full_res["status"],
                    "full_agents_completed": full_agents,
                },
                "memory_footprint": {
                    "tracemalloc_peak_mb": round(peak_bytes / (1024 * 1024), 2),
                },
                "large_file_ingestion": {
                    "csv_2000_rows_ms": csv_ms,
                    "csv_chunks": len(chunks_csv),
                    "markdown_50kb_ms": md_ms,
                    "markdown_chunks": len(chunks_md),
                },
            }
        finally:
            app_mod.DATA_DIR = orig_data_dir
            app_mod.REPOSITORY = orig_repo
            app_mod.PIPELINE = orig_pipeline
            app_mod.RATE_LIMITER.enabled = orig_rl

    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the isolated local mock performance baseline.")
    parser.add_argument("--output", type=Path, help="Optional path for a copy of the JSON output.")
    args = parser.parse_args()
    serialized = json.dumps(run_baseline(), indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized)
