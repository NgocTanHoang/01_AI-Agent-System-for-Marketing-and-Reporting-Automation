import pytest
import sqlite3
from unittest.mock import MagicMock, patch

from src.core.router_agent import MarketingRouterAgent
from src.core.llm import LLMResponse


def test_sql_self_correction_success_first_try():
    """Verify that when query execution succeeds immediately, no self-correction is triggered."""
    agent = MarketingRouterAgent()
    agent.data_tools = MagicMock()
    agent.data_tools.query_marketing_db.return_value = "| campaign_name | channel | roi |\n|---|---|---|\n| Campaign A | TikTok | 2.5 |"

    user_query = "show campaigns with highest roi"
    initial_sql = "SELECT campaign_name, channel, roi FROM marketing_campaigns"

    sql_query, sql_evidence = agent._execute_sql_with_self_correction(user_query, initial_sql)

    assert sql_query == initial_sql
    assert "Campaign A" in sql_evidence
    agent.data_tools.query_marketing_db.assert_called_once_with(initial_sql)


def test_sql_self_correction_heals_on_first_retry():
    """Verify that when the first query fails, it self-corrects and succeeds on the first retry."""
    agent = MarketingRouterAgent()
    agent.data_tools = MagicMock()
    agent.data_tools.repository = MagicMock()

    # Setup database tool mock return values
    # First call to query_marketing_db returns an error
    # Second call returns valid markdown table
    agent.data_tools.query_marketing_db.side_effect = [
        "SQL Error: no such column: TOPIC",
        "| keyword | mentions |\n|---|---|\n| tech | 100 |"
    ]

    # Mock the LLM router to return a corrected query on the first self-correction attempt
    agent.model_router = MagicMock()
    corrected_response = LLMResponse(
        content="SELECT keyword, total_mentions FROM social_sentiment ORDER BY total_mentions DESC LIMIT 10",
        provider="test",
        model="test-model",
        latency_ms=10,
    )
    agent.model_router.complete.return_value = corrected_response

    user_query = "show trending keywords"
    initial_sql = "SELECT TOPIC, mentions FROM social_sentiment"

    with patch("src.core.router_agent.logger") as mock_logger:
        sql_query, sql_evidence = agent._execute_sql_with_self_correction(user_query, initial_sql)

        # Assertions
        assert sql_query == "SELECT keyword, total_mentions FROM social_sentiment ORDER BY total_mentions DESC LIMIT 10"
        assert "tech" in sql_evidence
        
        # Verify self-correction telemetry logs
        mock_logger.warning.assert_any_call(
            "SQL Execution failed. Initiating Agentic self-correction attempt %d... Error: %s",
            1,
            "no such column: TOPIC",
        )
        
        # Check LLM planner re-invocation
        agent.model_router.complete.assert_called_once()
        call_kwargs = agent.model_router.complete.call_args[1]
        assert call_kwargs["agent_name"] == "Marketing SQL Planner"
        assert "Your previous SQL query FAILED" in call_kwargs["system_prompt"]
        assert "social_sentiment" in call_kwargs["user_prompt"]


def test_sql_self_correction_heals_on_second_retry():
    """Verify that when first and second queries fail, it self-corrects and succeeds on the second retry (attempt 2)."""
    agent = MarketingRouterAgent()
    agent.data_tools = MagicMock()
    agent.data_tools.repository = MagicMock()

    # Three queries: Initial (fails), Corrected 1 (fails), Corrected 2 (succeeds)
    agent.data_tools.query_marketing_db.side_effect = [
        "SQL Error: no such column: TOPIC",
        "Lá»—i: no such table: social_sentiment_wrong",
        "| keyword | mentions |\n|---|---|\n| tech | 100 |"
    ]

    agent.model_router = MagicMock()
    # Corrected response 1
    resp1 = LLMResponse(
        content="SELECT keyword FROM social_sentiment_wrong",
        provider="test",
        model="test-model",
        latency_ms=10,
    )
    # Corrected response 2
    resp2 = LLMResponse(
        content="SELECT keyword, total_mentions FROM social_sentiment",
        provider="test",
        model="test-model",
        latency_ms=10,
    )
    agent.model_router.complete.side_effect = [resp1, resp2]

    user_query = "show trending keywords"
    initial_sql = "SELECT TOPIC FROM social_sentiment"

    with patch("src.core.router_agent.logger") as mock_logger:
        sql_query, sql_evidence = agent._execute_sql_with_self_correction(user_query, initial_sql)

        assert sql_query == "SELECT keyword, total_mentions FROM social_sentiment"
        assert "tech" in sql_evidence
        
        # Verify self-correction attempt 1 and 2 logged
        mock_logger.warning.assert_any_call(
            "SQL Execution failed. Initiating Agentic self-correction attempt %d... Error: %s",
            1,
            "no such column: TOPIC",
        )
        mock_logger.warning.assert_any_call(
            "SQL Execution failed. Initiating Agentic self-correction attempt %d... Error: %s",
            2,
            "no such table: social_sentiment_wrong",
        )


def test_sql_self_correction_falls_back_after_exhaustion():
    """Verify that when all 2 self-correction attempts fail, it falls back to static query."""
    agent = MarketingRouterAgent()
    agent.data_tools = MagicMock()
    agent.data_tools.repository = MagicMock()

    # Initial (fails), Corrected 1 (fails), Corrected 2 (fails)
    agent.data_tools.query_marketing_db.side_effect = [
        "SQL Error: error 1",
        "SQL Error: error 2",
        "SQL Error: error 3",
        "| fallback_data |"
    ]

    agent.model_router = MagicMock()
    resp = LLMResponse(
        content="SELECT some_query",
        provider="test",
        model="test-model",
        latency_ms=10,
    )
    agent.model_router.complete.return_value = resp

    # Mock the fallback builder
    agent._fallback_sql_query = MagicMock(return_value="SELECT fallback_sql")

    user_query = "some query"
    initial_sql = "SELECT initial"

    with patch("src.core.router_agent.logger") as mock_logger:
        sql_query, sql_evidence = agent._execute_sql_with_self_correction(user_query, initial_sql)

        assert sql_query == "SELECT fallback_sql"
        assert sql_evidence == "| fallback_data |"

        # Verify warnings
        mock_logger.warning.assert_any_call(
            "SQL Execution failed. Initiating Agentic self-correction attempt %d... Error: %s",
            1,
            "error 1",
        )
        mock_logger.warning.assert_any_call(
            "SQL Execution failed. Initiating Agentic self-correction attempt %d... Error: %s",
            2,
            "error 2",
        )
        mock_logger.warning.assert_any_call(
            "All %d self-correction attempts exhausted. Falling back to static SQL builder.",
            2,
        )
