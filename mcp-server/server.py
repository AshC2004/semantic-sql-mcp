from dotenv import load_dotenv
load_dotenv()

import os
import urllib.request
import json
from fastmcp import FastMCP
import db

SEMANTIC_URL = os.environ.get("SEMANTIC_MAPPER_URL", "http://localhost:8000")
AC_URL = os.environ.get("ACCESS_CONTROL_URL", "http://localhost:8001")
API_KEY = os.environ.get("MCP_USER_API_KEY", "")
DEV_MODE = os.environ.get("MCP_DEV_MODE", "") == "1"

mcp = FastMCP("sql-explorer")

_user_cache = None


class AuthConfigError(RuntimeError, PermissionError, ValueError):
    """Raised when MCP_USER_API_KEY is missing without MCP_DEV_MODE=1."""


def _quote_ident(ident: str) -> str:
    return '"' + str(ident).replace('"', '""') + '"'


def _get_user():
    global _user_cache
    api_key = (API_KEY or os.environ.get("MCP_USER_API_KEY", "")).strip()
    dev_mode = DEV_MODE or os.environ.get("MCP_DEV_MODE", "").strip() == "1"
    if not api_key:
        if dev_mode:
            return None  # explicit MCP_DEV_MODE=1 opt-in
        raise AuthConfigError(
            "MCP_USER_API_KEY is not set. Set MCP_USER_API_KEY in .env or set "
            "MCP_DEV_MODE=1 to explicitly enable unauthenticated dev mode."
        )
    if _user_cache is None:
        try:
            req = urllib.request.Request(
                f"{AC_URL}/me",
                headers={"X-Api-Key": api_key},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                _user_cache = json.loads(resp.read())
        except Exception as e:
            raise RuntimeError(
                f"Access Control service unreachable at {AC_URL}. "
                f"Start the microservices first (run start.sh). Error: {e}"
            )
    return _user_cache


def _guard(table_name: str):
    user = _get_user()
    if user is None:
        return
    if table_name not in user.get("allowed_tables", []):
        raise PermissionError(
            f"'{table_name}' is not accessible for team={user['team']} role={user['role']}"
        )


@mcp.tool()
def whoami() -> dict:
    """Return the current user's identity, role, team, and accessible tables."""
    user = _get_user()
    if not user:
        return {
            "mode": "dev",
            "warning": "WARNING: Authentication and access control are DISABLED (MCP_DEV_MODE=1). Do not use in production.",
            "note": "WARNING: No MCP_USER_API_KEY set (MCP_DEV_MODE=1); access control is off",
        }
    return user


@mcp.tool()
def list_schemas() -> list[str]:
    """Return all user-facing schemas in the database."""
    return db.get_schemas()


@mcp.tool()
def list_tables(schema: str = "public") -> list[dict]:
    """List tables visible to the current user."""
    user  = _get_user()
    tables = db.get_tables(schema)
    if user is None:
        return tables
    allowed = user.get("allowed_tables", [])
    return [t for t in tables if t["name"] in allowed]


@mcp.tool()
def describe_table(table_name: str, schema: str = "public") -> dict:
    """Return columns and indexes for a table."""
    _guard(table_name)
    return {
        "columns": db.get_columns(table_name, schema),
        "indexes": db.get_indexes(table_name, schema),
    }


@mcp.tool()
def query(sql: str, limit: int = 100) -> dict:
    """Run a read-only SQL query. RLS is enforced at the database level based on your role."""
    return db.run_query(sql, limit, user_ctx=_get_user())


@mcp.tool()
def explain(sql: str, analyze: bool = False) -> list[dict]:
    """Get the Postgres query plan with your RLS context applied. Set analyze=True to run EXPLAIN ANALYZE."""
    return db.get_explain(sql, analyze, user_ctx=_get_user())


@mcp.tool()
def table_info(table_name: str, schema: str = "public") -> dict:
    """Return the table description and per-column comments. Use to understand column semantics and cross-table mappings."""
    _guard(table_name)
    return db.get_comments(table_name, schema)


@mcp.tool()
def suggest_join(from_table: str, to_table: str) -> dict:
    """Ask the Semantic Mapper which columns to JOIN on between two tables."""
    _guard(from_table)
    _guard(to_table)
    url = f"{SEMANTIC_URL}/join-path?from_table={from_table}&to_table={to_table}"
    with urllib.request.urlopen(url) as resp:
        return json.loads(resp.read())


@mcp.tool()
def list_concepts() -> list[dict]:
    """List all semantic concepts (customer, geography, money, etc.)."""
    url = f"{SEMANTIC_URL}/concepts"
    with urllib.request.urlopen(url) as resp:
        return json.loads(resp.read())


@mcp.tool()
def concept_columns(concept: str) -> list[dict]:
    """Return every table+column tagged with a given concept, filtered to tables you can access."""
    user = _get_user()
    url  = f"{SEMANTIC_URL}/concepts/{concept}/columns"
    with urllib.request.urlopen(url) as resp:
        cols = json.loads(resp.read())
    if user is None:
        return cols
    allowed = user.get("allowed_tables", [])
    return [c for c in cols if c["table"] in allowed]


@mcp.tool()
def compare_metric(concept: str) -> dict:
    """
    Show how a concept maps across teams — e.g. 'money' maps to deal_value, spend, amount
    depending on which team's table you're looking at. Returns aggregates from each accessible table.
    """
    user = _get_user()

    url = f"{SEMANTIC_URL}/concepts/{concept}/columns"
    try:
        with urllib.request.urlopen(url) as resp:
            cols = json.loads(resp.read())
    except Exception:
        return {"concept": concept, "error": f"Concept '{concept}' not found in semantic registry"}

    allowed = user.get("allowed_tables", []) if user else [c["table"] for c in cols]
    cols    = [c for c in cols if c["table"] in allowed]

    if not cols:
        return {
            "concept": concept,
            "error":   "No accessible tables are tagged with this concept",
            "note":    "Check your role permissions or try list_concepts() to see available concepts",
        }

    results = []
    for mapping in cols:
        table   = mapping["table"]
        column  = mapping["column"]
        q_table = _quote_ident(table)
        q_col   = _quote_ident(column)
        try:
            agg = db.run_query(
                f"SELECT COUNT(*) AS row_count, "
                f"ROUND(SUM({q_col})::numeric, 2) AS total, "
                f"ROUND(AVG({q_col})::numeric, 2) AS average "
                f"FROM {q_table}",
                limit=1,
                user_ctx=user,
            )
            results.append({
                "table":       table,
                "column_name": column,
                "row_count":   row.get("row_count"),
                "total":       row.get("total"),
                "average":     row.get("average"),
            })
        except Exception as e:
            results.append({"table": table, "column_name": column, "error": str(e)})

    return {
        "concept":  concept,
        "note":     f"Each row uses a different column name — all represent '{concept}'",
        "mappings": results,
    }


@mcp.tool()
def query_history(limit: int = 20) -> dict:
    """
    Show recent query history from the audit log.
    Analysts and managers see only their own queries.
    Directors and admins see all users' queries.
    """
    user = _get_user()

    user_name = user["full_name"] if user and user["role"] in ("analyst", "manager") else None
    return db.get_audit_log(limit=limit, user_name=user_name)


@mcp.tool()
def cache_stats() -> dict:
    """
    Show query cache statistics: total entries, live vs expired, and total cache hits.
    Use this to demonstrate caching effectiveness during a demo or performance review.
    """
    return db.get_cache_stats()


@mcp.tool()
def cache_invalidate() -> dict:
    """
    Clear the entire query cache. Directors and admins only.
    Use after schema changes or when stale results are suspected.
    """
    user = _get_user()
    if user and user["role"] not in ("director", "admin"):
        raise PermissionError("Only directors and admins can invalidate the cache")
    return db.invalidate_cache()


@mcp.tool()
def query_async(sql: str, limit: int = 100) -> dict:
    """
    Run a query in the background and return a task_id immediately.
    Use for long-running queries (>5s). Call get_task_result(task_id) to fetch results.
    """
    task_id = db.run_query_async(sql, limit, user_ctx=_get_user())
    return {
        "task_id": task_id,
        "status":  "pending",
        "note":    "Call get_task_result(task_id) to check status and retrieve results.",
    }


@mcp.tool()
def get_task_result(task_id: str) -> dict:
    """
    Retrieve the status and result of a background query submitted with query_async.
    Status values: pending → running → done | error.
    When status is 'done', the result field contains columns, rows, and row_count.
    """
    user = _get_user()
    user_name = user["full_name"] if user else "dev"
    return db.get_task_result(task_id, user_name=user_name)


if __name__ == "__main__":
    mcp.run()
