from __future__ import annotations

from src.init_db import init_db
from src.core.repository import DatabaseTool
from src.core.router_agent import MarketingRouterAgent
from src.tools import EnterpriseDataTools
from src.vector_db import BrandKnowledgeDB


def test_database_tool_executes_safe_read_only_query_and_has_indexes(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repository = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")

    rows = repository.execute_safe_query(
        "SELECT campaign_name, channel, roi FROM marketing_campaigns ORDER BY roi DESC LIMIT 3"
    )
    indexes = repository.list_indexes()

    assert len(rows) == 3
    assert rows[0]["campaign_name"]
    assert "idx_campaigns_channel_roi" in indexes["marketing_campaigns"]
    assert "idx_sales_campaign_id" in indexes["sales"]


def test_enterprise_data_tools_blocks_destructive_sql(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    tools = EnterpriseDataTools(db_path=str(db_path))

    response = tools.query_marketing_db("DELETE FROM sales WHERE id = 1")

    assert "SQL Error" in response or "chá»‰ cháº¥p nháº­n lá»‡nh SELECT" in response.lower() or "blocked" in response.lower()


def test_database_tool_blocks_sqlite_system_table_access(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repository = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")

    try:
        repository.execute_safe_query("SELECT name FROM sqlite_master ORDER BY name LIMIT 5")
    except ValueError as exc:
        assert "blocked system object" in str(exc).lower()
    else:
        raise AssertionError("sqlite system table access should be blocked")


def test_brand_knowledge_search_formats_similarity_results():
    class FakeCollection:
        def count(self):
            return 2

        def query(self, query_texts, n_results, where=None):
            assert query_texts == ["AI productivity messaging"]
            assert n_results == 2
            assert where == {"$and": [{"channel": "TikTok"}, {"tone_of_voice": "creator"}]}
            return {
                "documents": [[
                    "Brand voice: premium, confident, and helpful.",
                    "Campaign message: emphasize AI productivity.",
                ]],
                "metadatas": [[
                    {"source_file": "brand_guideline.txt"},
                    {"source_file": "campaign_playbook.txt"},
                ]],
                "distances": [[0.12, 0.37]],
            }

    kb = object.__new__(BrandKnowledgeDB)
    kb._collection = FakeCollection()

    output = kb.search("AI productivity messaging", n_results=5, where={"channel": "TikTok", "tone_of_voice": "creator"})

    assert "brand_guideline.txt" in output
    assert "campaign_playbook.txt" in output
    assert "Relevance" in output


def test_brand_knowledge_metadata_infers_filterable_tags():
    metadata = BrandKnowledgeDB._build_chunk_metadata(
        "tiktok_findx_playbook.txt",
        "Tone-of-voice sang trá»ng cho dÃ²ng Find X khi cháº¡y TikTok video creator.",
        0,
        3,
    )

    assert metadata["channel"] == "TikTok"
    assert metadata["product_line"] == "Find X"
    assert metadata["tone_of_voice"] in {"premium", "creator"}


def test_router_agent_infers_vector_filters():
    agent = MarketingRouterAgent()

    filters = agent._infer_vector_filters(
        "Dá»±a vÃ o tone-of-voice ná»™i bá»™ cho dÃ²ng Find X trÃªn TikTok, hÃ£y viáº¿t ká»‹ch báº£n video."
    )

    assert filters == {
        "channel": "TikTok",
        "product_line": "Find X",
        "tone_of_voice": "creator",
    }

