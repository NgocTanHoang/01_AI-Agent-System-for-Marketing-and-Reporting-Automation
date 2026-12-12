from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as app_mod
from src.core.pipeline import CorePipelineService
from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.rag.processing import KnowledgeIngestionPipeline
from src.rag.schemas import RetrievalRequest
from src.rag.service import KnowledgeRAGService
from src.vector_db import BrandKnowledgeDB, SimpleHashEmbeddingFunction


def _seed_published_knowledge(tmp_path: Path, chroma_dir: Path, knowledge_layer) -> KnowledgeRAGService:
    rag_svc = KnowledgeRAGService(
        lifecycle_db_path=tmp_path / "knowledge_lifecycle.db",
        chroma_db_path=chroma_dir,
        bm25_index_path=chroma_dir / "bm25_index_v2.json",
        embedding_fn=SimpleHashEmbeddingFunction(),
        knowledge_layer=knowledge_layer,
    )
    ingestor = KnowledgeIngestionPipeline()
    docs = [
        (
            "uat_brand_concept.md",
            "uat_brand_concept",
            "Brand Positioning Concept",
            "CONCEPT",
            "brand_management",
            "# Brand Positioning\n\nBrand positioning defines how NovaPhone X1 differentiates on 120Hz AMOLED and camera value for Gen Z in Vietnam.",
        ),
        (
            "uat_framework.md",
            "uat_framework",
            "STP & SWOT Selection Rule",
            "FRAMEWORK",
            "marketing_strategy_planning",
            "# STP Framework\n\nApply Segmentation-Targeting-Positioning only for strategic multi-segment planning; omit for simple KPI lookups.",
        ),
        (
            "uat_campaign_case.md",
            "uat_campaign_case",
            "TikTok & Shopee Campaign Case",
            "CASE_STUDY",
            "digital_social_marketing",
            "# Campaign Case Study\n\nVietnam smartphone launch on TikTok Ads and Shopee achieved strong conversions; ROAS proxy uses revenue / budget.",
        ),
    ]
    for fname, sid, title, ktype, domain, content in docs:
        p = tmp_path / fname
        p.write_text(content, encoding="utf-8")
        raw = ingestor.extract(p)
        norm = ingestor.normalize(raw)
        cls_list = ingestor.classify(norm)
        chunks = ingestor.chunk_and_enrich(norm, cls_list, source_id=sid)
        rag_svc.create_source(
            source_id=sid,
            knowledge_id=f"uat.{sid}",
            title=title,
            knowledge_type=ktype,
            domain=domain,
            category="uat_seed",
            source_ref=fname,
            chunks=chunks,
            actor="uat_seeder",
            reason="UAT seed",
        )
        rag_svc.submit_for_review(sid, actor="uat_seeder", reason="review")
        rag_svc.verify_source(sid, actor="uat_seeder", reason="verify")
        rag_svc.publish_source(sid, actor="uat_seeder", reason="publish")
    rag_svc.rebuild_indexes()
    return rag_svc


@pytest.fixture()
def uat_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "marketing.db"
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    chroma_dir = tmp_path / "chromadb"
    chroma_dir.mkdir()
    content_dir = tmp_path / "marketing_content"
    content_dir.mkdir()
    init_db(str(db_path))

    monkeypatch.setenv("ENABLE_MOCK_LLM", "true")
    monkeypatch.setenv("DDGS_ENABLED", "false")

    repo = DatabaseTool(db_path=db_path, processed_dir=processed_dir)
    kb = BrandKnowledgeDB(db_path=str(chroma_dir), content_dir=str(content_dir), embedding_fn=SimpleHashEmbeddingFunction())
    svc = CorePipelineService(
        repository=repo,
        knowledge_db=kb,
        memory_db_path=tmp_path / "memory.db",
        rag_v2_enabled=True,
    )
    svc.settings.setdefault("retrieval", {})["rag_v2_enabled"] = True
    svc.settings["retrieval"]["chroma_persist_dir"] = str(chroma_dir)
    svc.settings["retrieval"]["bm25_index_path"] = str(chroma_dir / "bm25_index_v2.json")

    rag_svc = _seed_published_knowledge(tmp_path, chroma_dir, svc.knowledge_layer)
    svc.retrieval_gateway._rag_service = rag_svc
    svc.retrieval_gateway._lifecycle_db_path = tmp_path / "knowledge_lifecycle.db"

    monkeypatch.setattr(app_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app_mod, "REPOSITORY", repo)
    monkeypatch.setattr(app_mod, "PIPELINE", svc)
    app_mod.RATE_LIMITER.reset()

    client = TestClient(app_mod.app)
    return client, svc, rag_svc, tmp_path


def test_uat_01_marketing_concept(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Khái niệm Brand positioning là gì?", analysis_mode="fast")
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    assert dash["route_trace"]["route"] in {"vector", "hybrid", "sql"}
    assert len(dash.get("citations", [])) >= 1


def test_uat_02_framework_selection_and_anti_mechanical(uat_env):
    _, svc, _, _ = uat_env
    res_simple = svc.run_pipeline_sync(user_query="Tổng doanh thu là bao nhiêu?", analysis_mode="fast")
    dash_simple = svc.get_dashboard_data(run_id=res_simple["run_id"])
    assert res_simple["status"] == "COMPLETED"
    assert "Data Analyst Agent" in [a["name"] for a in dash_simple["agent_status"]]

    res_strat = svc.run_pipeline_sync(user_query="Đề xuất chiến lược STP và SWOT cho NovaPhone X1", analysis_mode="full")
    assert res_strat["status"] == "COMPLETED"
    assert "STP" in res_strat["report_markdown"] or "SWOT" in res_strat["report_markdown"]


def test_uat_03_sales_analysis_5_regions_and_asp(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Phân tích doanh thu bán hàng theo 6 khu vực và ASP", analysis_mode="fast")
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    regions = dash["charts"]["region_breakdown"]["labels"]
    assert set(regions) >= {
        "Đông Nam Bộ",
        "Đồng bằng sông Hồng",
        "Bắc Trung Bộ và Duyên hải miền Trung",
        "Đồng bằng sông Cửu Long",
        "Trung du và miền núi phía Bắc",
        "Tây Nguyên",
    }
    assert dash["charts"]["product_matrix"]["meta"]["asp_display"]


def test_uat_04_campaign_analysis_8_channels_and_proxy(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Phân tích hiệu suất chiến dịch marketing theo kênh", analysis_mode="full")
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    assert len(dash["charts"]["channel_performance"]["labels"]) == 8
    labels = [c["label"] for c in dash["kpi_cards"]]
    assert any("Proxy" in lbl for lbl in labels)


def test_uat_05_deterministic_metrics_asp_vs_aov_unsupported(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Tính ASP, AOV, CTR và CPC hiện tại", analysis_mode="fast")
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    assert dash["charts"]["product_matrix"]["meta"]["aov_status"] == "UNSUPPORTED"
    ctr_card = next(c for c in dash["kpi_cards"] if c["key"] == "ctr")
    cpc_card = next(c for c in dash["kpi_cards"] if c["key"] == "cpc")
    assert ctr_card["display_value"] == "N/A (Unsupported)"
    assert cpc_card["display_value"] == "N/A (Unsupported)"


def test_uat_06_competitor_research(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Phân tích giá và cấu hình đối thủ cạnh tranh smartphone", analysis_mode="full")
    assert res["status"] == "COMPLETED"
    assert res["report_markdown"]


def test_uat_07_product_analysis(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Phân tích hiệu suất từng dòng sản phẩm bán chạy nhất và kém nhất", analysis_mode="full")
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    assert len(dash["charts"]["product_sales_ranking"]["labels"]) > 0
    assert len(dash["charts"]["product_matrix"]["datasets"][0]["data"]) > 0


def test_uat_08_benchmark_query_with_context_guardrail(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(
        user_query="Benchmark CTR ngành smartphone tại Việt Nam là bao nhiêu?",
        analysis_mode="fast",
        data_source="hybrid",
    )
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    assert dash.get("abstention") is not None or any(
        "Benchmark Guardrail" in str(log.get("message", "")) for log in dash.get("agent_logs", [])
    )


def test_uat_09_missing_data_abstention(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(
        user_query="Cho tôi biết chính xác CTR, CPC, AOV và true_profit từ clicks và COGS",
        analysis_mode="fast",
    )
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    assert "AOV" in res["response_markdown"] or "chưa khả dụng" in res["response_markdown"] or dash.get("abstention") is not None


def test_uat_10_report_with_citations_section(uat_env):
    _, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Tạo báo cáo chiến lược thương hiệu NovaPhone X1", analysis_mode="full")
    assert res["status"] == "COMPLETED"
    assert "## Verified Evidence & Citations" in res["report_markdown"]


def test_uat_11_upload_new_document_via_api(uat_env):
    client, _, _, _ = uat_env
    up = client.post(
        "/api/knowledge/upload",
        files={
            "file": (
                "q4_promo_playbook.md",
                b"# Q4 Promo Playbook\n\nFlashSaleZeta99 campaign offers 15% bundle discount for NovaPhone X1 accessories.",
                "text/markdown",
            )
        },
        data={"title": "Q4 Promo Playbook", "domain": "brand_management", "knowledge_type": "BEST_PRACTICE"},
    )
    assert up.status_code == 200
    payload = up.json()
    assert payload["ok"] is True
    assert payload["lifecycle_status"] == "DRAFT"
    assert payload["chunk_count"] >= 1


def test_uat_12_update_knowledge_publish_reindex_and_retrieve(uat_env):
    client, svc, _, tmp_path = uat_env
    up = client.post(
        "/api/knowledge/upload",
        files={
            "file": (
                "holiday_offer.md",
                b"# Holiday Offer\n\nMegaBundleAlpha2026 includes wireless earbuds with NovaPhone X1 purchases.",
                "text/markdown",
            )
        },
        data={"title": "Holiday Offer", "domain": "brand_management", "knowledge_type": "CASE_STUDY"},
    )
    assert up.status_code == 200
    sid = up.json()["source_id"]

    for act in ["submit_for_review", "verify", "publish"]:
        tr = client.post(f"/api/knowledge/items/{sid}/transition", json={"action": act, "actor": "uat", "reason": act})
        assert tr.status_code == 200
    assert client.post("/api/knowledge/reindex").status_code == 200

    fresh_rag = KnowledgeRAGService(
        lifecycle_db_path=tmp_path / "knowledge_lifecycle.db",
        chroma_db_path=tmp_path / "chromadb",
        bm25_index_path=tmp_path / "chromadb" / "bm25_index_v2.json",
        embedding_fn=SimpleHashEmbeddingFunction(),
        knowledge_layer=svc.knowledge_layer,
    )
    grounded, _ = fresh_rag.query_grounded_with_trace(
        RetrievalRequest(query="MegaBundleAlpha2026 wireless earbuds", top_k=5, retrieval_mode="bm25"),
        rag_v2_enabled=True,
    )
    assert any(c.source_id == sid for c in grounded.citations)


def test_uat_13_run_history_pin_and_reopen(uat_env):
    client, svc, _, _ = uat_env
    res = svc.run_pipeline_sync(user_query="Báo cáo tổng quan hiệu suất", analysis_mode="fast")
    rid = res["run_id"]

    runs = client.get("/api/runs").json()
    assert any(r["run_id"] == rid for r in runs["runs"])

    pin = client.patch(f"/api/runs/{rid}/pin", json={"pinned": True})
    assert pin.status_code == 200 and pin.json()["pinned"] is True

    pinned_list = client.get("/api/runs?pinned=true").json()
    assert any(r["run_id"] == rid for r in pinned_list["runs"])

    detail = client.get(f"/api/runs/{rid}")
    assert detail.status_code == 200
    assert detail.json()["run_id"] == rid
    assert "dashboard_data" in detail.json()


def test_uat_14_provider_backend_failure_bounded_degradation(uat_env, monkeypatch):
    _, svc, rag_svc, _ = uat_env

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated ChromaDB/Provider outage")

    monkeypatch.setattr(rag_svc, "query_grounded_with_trace", _boom)
    res = svc.run_pipeline_sync(user_query="Giải thích Brand positioning NovaPhone X1", analysis_mode="fast")
    assert res["status"] == "COMPLETED"
    dash = svc.get_dashboard_data(run_id=res["run_id"])
    assert all(c.get("source_id") == "knowledge_registry" for c in dash.get("citations", []))
