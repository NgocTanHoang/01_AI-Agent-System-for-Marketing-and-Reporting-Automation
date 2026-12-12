from __future__ import annotations

import concurrent.futures

import pytest

from src.core.repository import DatabaseTool
from src.init_db import init_db
from src.tools import EnterpriseDataTools


def test_sqlite_schema_wal_and_concurrent_reads(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")

    assert repo.validate_schema() == []
    status = repo.storage_status()
    assert status["read_only"] is True
    assert status["wal_active"] is True
    assert status["busy_timeout_ms"] >= 1000

    def run_read(idx: int):
        rows = repo.execute_safe_query(f"SELECT id, model_name FROM sales ORDER BY id ASC LIMIT 5")
        return len(rows)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(run_read, range(16)))
    assert all(count == 5 for count in results)


@pytest.mark.parametrize(
    "blocked_sql",
    [
        "",
        "   ",
        "UPDATE sales SET units_sold = 0",
        "DELETE FROM sales WHERE id = 1",
        "DROP TABLE sales",
        "INSERT INTO sales (id) VALUES (99999)",
        "REPLACE INTO sales (id) VALUES (99999)",
        "PRAGMA table_info(sales)",
        "ATTACH DATABASE 'evil.db' AS evil",
        "EXPLAIN SELECT * FROM sales",
        "SELECT name FROM sqlite_master",
        "SELECT name FROM sqlite_schema",
        "SELECT name FROM sqlite_temp_schema",
        "SELECT load_extension('evil')",
        "SELECT * FROM sales -- comment bypass",
        "SELECT * FROM sales /* block comment */",
        "SELECT * FROM sales; DROP TABLE sales;",
    ],
)
def test_database_tool_blocks_unsafe_and_injection_queries(tmp_path, blocked_sql):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")

    with pytest.raises(ValueError):
        repo.validate_dynamic_query(blocked_sql)


def test_database_tool_enforces_limit_even_with_limit_literal(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repo = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")

    validated = repo.validate_dynamic_query("SELECT * FROM sales WHERE region = 'LIMIT'")
    assert validated.endswith("LIMIT 50")


def test_enterprise_data_tools_handles_syntax_error_safely(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    tools = EnterpriseDataTools(db_path=str(db_path))

    err_response = tools.query_marketing_db("SELECT nonexistent_col FROM sales LIMIT 5")
    assert "SQL Error:" in err_response
