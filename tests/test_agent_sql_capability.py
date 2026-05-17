from src.init_db import init_db
from src.obsidian.capability_eval import SQL_CASES, SQLCapabilityAgent, SQLSafetyValidator, execute_sql
from src.obsidian.repository import DatabaseTool


def test_sql_capability_queries_are_safe_and_executable(tmp_path):
    db_path = tmp_path / "marketing.db"
    init_db(str(db_path))
    repository = DatabaseTool(db_path=db_path, processed_dir=tmp_path / "processed")
    agent = SQLCapabilityAgent()

    for case in SQL_CASES:
        sql = agent.generate_sql(case.question)
        safe, issues = SQLSafetyValidator.validate(sql)
        assert safe, f"{case.question} failed safety validation: {issues}"

        rows = execute_sql(repository, sql)
        assert rows, f"{case.question} returned no rows"
        returned_columns = rows[0].keys()
        for column in case.expected_columns:
            assert column in returned_columns, f"{case.question} missing expected column {column}"
