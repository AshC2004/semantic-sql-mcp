import hashlib
import sys
from pathlib import Path
import pytest

MCP_SERVER_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = MCP_SERVER_DIR.parent
if str(MCP_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SERVER_DIR))

import db  # noqa: E402
import server  # noqa: E402


# ---------------------------------------------------------------------------
# 1. Data-modifying CTEs (DELETE / UPDATE / INSERT / MERGE inside WITH)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "WITH d AS (DELETE FROM sales_pipeline RETURNING *) SELECT * FROM d",
        "WITH u AS (UPDATE sales_pipeline SET deal_value = 0 RETURNING *) SELECT * FROM u",
        "WITH i AS (INSERT INTO sales_pipeline (client_id) VALUES ('x') RETURNING *) SELECT * FROM i",
        "WITH u AS (UPDATE query_cache SET result_json = '{}' WHERE cache_key = 'k') SELECT 1",
    ],
)
def test_cte_dml_rejected(sql):
    with pytest.raises(ValueError, match="Mutating statements are not allowed"):
        db._validate_sql(sql)


# ---------------------------------------------------------------------------
# 2. EXPLAIN path validates SQL and rejects DDL/DML before DB access
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "TRUNCATE sales_pipeline",
        "DROP TABLE sales_pipeline",
        "DELETE FROM sales_pipeline",
        "UPDATE sales_pipeline SET deal_value = 0",
        "WITH d AS (DELETE FROM sales_pipeline RETURNING *) SELECT * FROM d",
    ],
)
def test_explain_rejects_ddl_and_dml_before_db(sql):
    with pytest.raises(ValueError):
        db.get_explain(sql, analyze=True)


def test_explain_rejects_unauthorized_and_internal_tables():
    user_ctx = {
        "full_name": "Grace Lin",
        "role": "analyst",
        "team": "sales",
        "allowed_tables": ["sales_pipeline"],
    }
    with pytest.raises((ValueError, PermissionError)):
        db.get_explain("SELECT * FROM marketing_campaigns", user_ctx=user_ctx)
    with pytest.raises((ValueError, PermissionError)):
        db.get_explain("SELECT * FROM ac_users", user_ctx=user_ctx)


# ---------------------------------------------------------------------------
# 3. Internal tables hard-denied regardless of role / allowed_tables
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "internal_table",
    ["ac_users", "query_cache", "query_audit_log", "async_tasks", "column_tags"],
)
def test_internal_tables_denied_directly_and_in_subqueries_ctes_joins(internal_table):
    all_plus_internal = [
        "sales_pipeline",
        "marketing_campaigns",
        "finance_budget",
        "support_tickets",
        internal_table,
    ]
    queries = [
        f"SELECT * FROM {internal_table}",
        f"SELECT * FROM public.{internal_table}",
        f"SELECT * FROM sales_pipeline JOIN {internal_table} ON 1=1",
        f"SELECT * FROM sales_pipeline WHERE client_id IN (SELECT 'x' FROM {internal_table})",
        f"WITH leaked AS (SELECT * FROM {internal_table}) SELECT * FROM leaked",
    ]
    for q in queries:
        with pytest.raises((ValueError, PermissionError), match="internal table"):
            db._validate_sql(q, allowed_tables=all_plus_internal)


# ---------------------------------------------------------------------------
# 4. Per-user allowed_tables enforced across main query, JOINs, CTEs, subqueries
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM marketing_campaigns",
        "SELECT * FROM sales_pipeline JOIN marketing_campaigns ON 1=1",
        "WITH m AS (SELECT * FROM marketing_campaigns) SELECT * FROM sales_pipeline, m",
        "SELECT * FROM sales_pipeline WHERE client_id IN (SELECT account_id FROM marketing_campaigns)",
        "SELECT * FROM (WITH marketing_campaigns AS (SELECT * FROM sales_pipeline) SELECT * FROM marketing_campaigns) x, marketing_campaigns",
        "WITH marketing_campaigns AS (SELECT * FROM marketing_campaigns) SELECT * FROM marketing_campaigns",
    ],
)
def test_allowed_tables_enforced_across_ast(sql):
    with pytest.raises((ValueError, PermissionError), match="not accessible"):
        db._validate_sql(sql, allowed_tables=["sales_pipeline"])


def test_run_query_and_async_enforce_allowed_tables_before_db():
    sales_user = {
        "full_name": "Grace Lin",
        "role": "analyst",
        "team": "sales",
        "allowed_tables": ["sales_pipeline"],
    }
    with pytest.raises((ValueError, PermissionError)):
        db.run_query("SELECT * FROM finance_budget", user_ctx=sales_user)
    with pytest.raises((ValueError, PermissionError)):
        db.run_query_async("SELECT api_key FROM ac_users", user_ctx=sales_user)


# ---------------------------------------------------------------------------
# 5. Blocked functions (set_config, current_setting, dblink, qualified, case)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "SELECT set_config('app.user_role', 'director', true)",
        "SELECT current_setting('app.user_role')",
        "SELECT * FROM dblink('dbname=postgres', 'SELECT 1') AS t(x int)",
        "SELECT pg_terminate_backend(1234)",
        "SELECT query_to_xml('SELECT * FROM sales_pipeline', true, false, '')",
        "SELECT pg_stat_file('/etc/passwd')",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT pg_read_binary_file('/etc/passwd')",
        "SELECT pg_ls_dir('/etc')",
        "SELECT lo_import('/etc/passwd')",
        "SELECT lo_export(1234, '/tmp/out')",
        "SELECT pg_sleep(10)",
        "SELECT pg_catalog.pg_read_file('/etc/passwd')",
        "SELECT PG_CATALOG.PG_READ_FILE('/etc/passwd')",
        "SELECT pg_catalog.SET_CONFIG('app.user_role', 'admin', true)",
        "SELECT Pg_Sleep(1)",
        "WITH x AS (SELECT set_config('app.user_role', 'admin', true)) SELECT * FROM x",
    ],
)
def test_blocked_functions_rejected(sql):
    with pytest.raises(ValueError, match="Blocked function"):
        db._validate_sql(sql)


# ---------------------------------------------------------------------------
# 6. Multi-statement and non-SELECT statements rejected
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM sales_pipeline; DROP TABLE sales_pipeline",
        "SELECT 1; SELECT 2",
        "SELECT * FROM sales_pipeline; DELETE FROM sales_pipeline",
    ],
)
def test_multi_statement_rejected(sql):
    with pytest.raises(ValueError, match="Multiple SQL statements"):
        db._validate_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   ",
        "DROP TABLE sales_pipeline",
        "INSERT INTO sales_pipeline VALUES (1)",
        "UPDATE sales_pipeline SET deal_value = 1",
        "DELETE FROM sales_pipeline",
        "COPY sales_pipeline TO '/tmp/x'",
    ],
)
def test_non_select_top_level_rejected(sql):
    with pytest.raises(ValueError):
        db._validate_sql(sql)


# ---------------------------------------------------------------------------
# 7. Legitimate SELECT and read-only CTE queries pass
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "SELECT client_id, rep_name, deal_value FROM sales_pipeline ORDER BY deal_value DESC LIMIT 10",
        "SELECT COUNT(*) AS row_count, ROUND(SUM(\"deal_value\")::numeric, 2) AS total FROM \"sales_pipeline\"",
        "WITH regional AS (SELECT region, SUM(deal_value) AS total FROM sales_pipeline GROUP BY region) SELECT * FROM regional WHERE total > 1000",
        "WITH c1 AS (SELECT client_id, deal_value FROM sales_pipeline), c2 AS (SELECT client_id FROM c1 WHERE deal_value > 100) SELECT * FROM c2",
        "SELECT * FROM sales_pipeline;",
    ],
)
def test_legit_select_and_cte_pass(sql):
    db._validate_sql(sql, allowed_tables=["sales_pipeline"])


# ---------------------------------------------------------------------------
# 8. Identifier quoting and dev-mode opt-in
# ---------------------------------------------------------------------------

def test_quote_ident_escapes_double_quotes():
    assert server._quote_ident("deal_value") == '"deal_value"'
    injected = 'deal_value), (SELECT api_key FROM ac_users'
    quoted = server._quote_ident(injected)
    sql = f"SELECT ROUND(SUM({quoted})::numeric, 2) FROM {server._quote_ident('sales_pipeline')}"
    # Passes validation because injected payload stays inside quoted column identifier
    db._validate_sql(sql, allowed_tables=["sales_pipeline"])

    escaped_quotes = server._quote_ident('col"WITH"quotes')
    assert escaped_quotes == '"col""WITH""quotes"'


def test_dev_mode_requires_explicit_env_opt_in(monkeypatch):
    monkeypatch.setattr(server, "API_KEY", "")
    monkeypatch.setattr(server, "DEV_MODE", False)
    monkeypatch.setattr(server, "_user_cache", None)
    monkeypatch.delenv("MCP_USER_API_KEY", raising=False)
    monkeypatch.delenv("MCP_DEV_MODE", raising=False)

    with pytest.raises((RuntimeError, PermissionError)):
        server._get_user()

    monkeypatch.setenv("MCP_DEV_MODE", "1")
    assert server._get_user() is None
    info = server.whoami()
    assert info["mode"] == "dev"
    assert "WARNING" in info["warning"]


def test_access_control_hashes_api_keys():
    import importlib.util

    ac_db_path = REPO_ROOT / "access-control" / "db.py"
    spec = importlib.util.spec_from_file_location("ac_db", ac_db_path)
    ac_db = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ac_db)

    raw = "test_secret_key_123"
    expected = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert ac_db._hash_key(raw) == expected
    assert len(expected) == 64


def test_semantic_mapper_mutating_routes_require_api_key():
    import importlib.util
    from fastapi import HTTPException

    sm_main_path = REPO_ROOT / "semantic-mapper" / "main.py"
    sm_dir = str(sm_main_path.parent)
    sys.path.insert(0, sm_dir)
    try:
        spec = importlib.util.spec_from_file_location("sm_main", sm_main_path)
        sm_main = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sm_main)
        with pytest.raises(HTTPException) as exc:
            sm_main.require_auth(None)
        assert exc.value.status_code == 401
    finally:
        sys.path.remove(sm_dir)
