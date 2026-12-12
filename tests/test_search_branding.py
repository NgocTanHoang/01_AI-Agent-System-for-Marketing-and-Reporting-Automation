from __future__ import annotations

import json

from src.core.agents import MARKETING_SYSTEM_CONSTRAINT, MarketingAgents
from src.core.search import DDGSSearchTool
from src.vector_db import BrandKnowledgeDB


def test_ddgs_search_tool_expands_generic_query_with_didongviet_anchor():
    expanded = DDGSSearchTool.expand_query("Phân tích chiến dịch Find X9 Pro")

    assert "Di Động Việt" in expanded
    assert "Find X9 Pro" in expanded
    assert "khuyến mãi" in expanded


def test_ddgs_search_tool_keeps_explicit_brand_query_stable():
    original = "Di Động Việt Find X9 Pro chương trình khuyến mãi"

    assert DDGSSearchTool.expand_query(original) == original


def test_marketing_system_constraint_positions_didongviet_as_store_owner():
    assert "Chief Marketing AI Agent for 'Di Dong Viet' (didongviet.vn)" in MARKETING_SYSTEM_CONSTRAINT
    assert "All internal sales numbers from SQLite belong to Di Dong Viet's sales performance." in MARKETING_SYSTEM_CONSTRAINT


def test_report_writer_prompt_mentions_didongviet_recommendation_context():
    class FakeExporter:
        @staticmethod
        def report_contract_prompt() -> str:
            return "## 1. Summary"

    prompt = MarketingAgents.build_report_writer_system_prompt(FakeExporter())

    assert "AI Marketing Workspace" in prompt
    assert "Di Dong Viet" in prompt


def test_brand_knowledge_manifest_refreshes_when_content_changes(tmp_path):
    content_dir = tmp_path / "marketing_content"
    content_dir.mkdir()
    (content_dir / "didongviet.txt").write_text("Di Dong Viet trade-in offer for flagship launch", encoding="utf-8")

    kb = BrandKnowledgeDB.__new__(BrandKnowledgeDB)
    kb._content_dir = str(content_dir)
    kb._manifest_path = tmp_path / "brand_knowledge_manifest.json"
    kb.count = lambda: 0

    captured: list[bool] = []

    def fake_index(force_reindex: bool = False):
        captured.append(force_reindex)
        return {"didongviet.txt": 1}

    kb.index_brand_files = fake_index

    changed = kb.ensure_brand_knowledge_fresh()

    assert changed is True
    assert captured == [True]
    stored = json.loads(kb._manifest_path.read_text(encoding="utf-8"))
    assert "didongviet.txt" in stored
