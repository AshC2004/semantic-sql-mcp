import os
import time
import hashlib
import json as _json
import threading
import uuid

import sqlglot
import sqlglot.expressions as exp
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.pool import NullPool

# blocked pg functions — AST walk catches schema-qualified and uppercase variants
_BLOCKED_FUNCS = {
    "pg_read_file", "pg_read_binary_file",
    "pg_ls_dir", "lo_export", "lo_import",
    "pg_sleep", "copy",
    "set_config", "current_setting", "dblink",
    "pg_terminate_backend", "query_to_xml", "pg_stat_file",
}

_INTERNAL_TABLES = {
    "ac_users",
    "query_cache",
    "query_audit_log",
    "async_tasks",
    "column_tags",
}


class SQLAccessError(ValueError, PermissionError):
    """Raised when a query violates SQL safety or table access controls."""

_CACHE_TTL = 300  # seconds

_engine = None


def _engine_():
    global _engine
    if _engine is None:
        url = os.environ.get("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL is not set")
        _engine = create_engine(url, poolclass=NullPool)
    return _engine


def _in_scope_ctes(table_node: exp.Table) -> set[str]:
    names = set()
    ancestors = set()
    curr = table_node.parent
    while curr is not None:
        ancestors.add(id(curr))
        curr = curr.parent
    curr = table_node.parent
    while curr is not None:
        with_clause = curr.args.get("with_")
        if isinstance(with_clause, exp.With):
            for cte in with_clause.expressions:
                if id(cte) in ancestors and not with_clause.args.get("recursive"):
                    continue
                if cte.alias_or_name:
                    names.add(cte.alias_or_name.lower())
        curr = curr.parent
    return names


def _validate_sql(sql: str, allowed_tables: list[str] | set[str] | None = None) -> None:
    if not sql or not sql.strip():
        raise ValueError("Empty or unparseable SQL")

    try:
        statements = [s for s in sqlglot.parse(sql, dialect="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise ValueError(f"SQL parse error: {e}")

    if not statements:
        raise ValueError("Empty or unparseable SQL")

    if len(statements) > 1:
        raise ValueError("Multiple SQL statements are not allowed")

    root = statements[0]

    # Top-level statement must be SELECT or WITH (CTE prefix for a SELECT)
    if not isinstance(root, (exp.Select, exp.With)):
        raise ValueError(
            f"Only SELECT queries are allowed. Got: {type(root).__name__}"
        )

    # Walk every node in the AST and reject DML anywhere (including inside CTEs) and blocked functions
    for node in root.walk():
        if isinstance(node, (exp.Delete, exp.Insert, exp.Update, exp.Merge)):
            raise ValueError(
                f"Mutating statements are not allowed inside queries: {type(node).__name__}"
            )
        if isinstance(node, (exp.Anonymous, exp.Func)):
            fname = (node.name or node.sql_name() or "").lower()
            if fname in _BLOCKED_FUNCS:
                raise ValueError(
                    f"Blocked function in query: '{fname}'. "
                    f"Prohibited: {', '.join(sorted(_BLOCKED_FUNCS))}"
                )

    for cte in root.find_all(exp.CTE):
        cname = (cte.alias_or_name or "").lower()
        if cname in _INTERNAL_TABLES:
            raise SQLAccessError(f"Access to internal table '{cname}' is denied")

    allowed_set = {t.lower() for t in allowed_tables} if allowed_tables is not None else None
    for table_node in root.find_all(exp.Table):
        tname = (table_node.name or "").lower()
        if not tname:
            continue
        if tname in _INTERNAL_TABLES:
            raise SQLAccessError(f"Access to internal table '{tname}' is denied")
        if not table_node.db and tname in _in_scope_ctes(table_node):
            continue
        if allowed_set is not None and tname not in allowed_set:
            raise SQLAccessError(
                f"Table '{tname}' is not accessible. Allowed tables: {sorted(allowed_set)}"
            )


def _set_session_ctx(conn, user_ctx: dict):
    conn.execute(text("SELECT set_config('app.user_role', :v, true)"), {"v": user_ctx["role"]})
    conn.execute(text("SELECT set_config('app.user_team', :v, true)"), {"v": user_ctx["team"]})
    conn.execute(text("SELECT set_config('app.user_name', :v, true)"), {"v": user_ctx["full_name"]})


# cache — keyed by (normalised sql + user identity) so RLS context is baked in

def _cache_key(sql: str, user_ctx: dict | None) -> str:
    norm = " ".join(sql.lower().split())
    if user_ctx:
        identity = f"{user_ctx['full_name']}|{user_ctx['role']}|{user_ctx['team']}"
    else:
        identity = "dev|dev|dev"
    return hashlib.sha256(f"{norm}|{identity}".encode()).hexdigest()


def _cache_get(conn, key: str) -> dict | None:
    row = conn.execute(
        text("SELECT result_json FROM query_cache WHERE cache_key = :k AND expires_at > NOW()"),
        {"k": key},
    ).fetchone()
    if row:
        conn.execute(
            text("UPDATE query_cache SET hit_count = hit_count + 1 WHERE cache_key = :k"),
            {"k": key},
        )
        conn.commit()
        return row[0]  # JSONB already decoded by psycopg2
    return None


def _cache_set(conn, key: str, sql: str, result: dict) -> None:
    # CAST() instead of ::jsonb — sqlalchemy trips on the :: syntax in named params
    conn.execute(
        text("""
            INSERT INTO query_cache (cache_key, sql_text, result_json, expires_at)
            VALUES (:k, :sql, CAST(:res AS jsonb), NOW() + INTERVAL '300 seconds')
            ON CONFLICT (cache_key) DO UPDATE
                SET result_json = EXCLUDED.result_json,
                    expires_at  = EXCLUDED.expires_at,
                    hit_count   = 0
        """),
        {"k": key, "sql": sql[:2000], "res": _json.dumps(result, default=str)},
    )
    conn.commit()




def run_query(sql: str, limit: int = 100, user_ctx: dict = None, use_cache: bool = True) -> dict:
    stripped = sql.strip().rstrip(";")

    # 1. validate SQL and table access
    allowed = user_ctx.get("allowed_tables") if user_ctx else None
    _validate_sql(stripped, allowed_tables=allowed)

    # 2. cache check
    cache_k = _cache_key(stripped, user_ctx)
    if use_cache:
        with _engine_().connect() as conn:
            cached = _cache_get(conn, cache_k)
            if cached is not None:
                cached["cache_hit"] = True
                return cached

    # 3. run it
    wrapped = f"SELECT * FROM ({stripped}) _q LIMIT {limit}"
    t0 = time.monotonic()

    with _engine_().connect() as conn:
        if user_ctx:
            _set_session_ctx(conn, user_ctx)
        result  = conn.execute(text(wrapped))
        cols    = list(result.keys())
        rows    = [dict(zip(cols, row)) for row in result]
        elapsed = int((time.monotonic() - t0) * 1000)

        # Audit log
        conn.execute(
            text("""
                INSERT INTO query_audit_log
                    (user_name, user_role, user_team, sql_text, row_count, duration_ms)
                VALUES (:name, :role, :team, :sql, :rc, :ms)
            """),
            {
                "name": user_ctx["full_name"] if user_ctx else "dev",
                "role": user_ctx["role"]      if user_ctx else "dev",
                "team": user_ctx["team"]      if user_ctx else "dev",
                "sql":  stripped[:2000],
                "rc":   len(rows),
                "ms":   elapsed,
            },
        )
        conn.commit()

    out = {"columns": cols, "rows": rows, "row_count": len(rows),
           "duration_ms": elapsed, "cache_hit": False}

    # 4. cache the result
    if use_cache:
        with _engine_().connect() as conn_c:
            _cache_set(conn_c, cache_k, stripped, out)

    return out


# async variant — caller polls get_task_result(task_id)

def run_query_async(sql: str, limit: int = 100, user_ctx: dict = None) -> str:
    """
    Validate sql, register a task row, launch a background thread, return task_id.
    The caller can poll get_task_result(task_id) for completion.
    psycopg2 releases the GIL during execute(), so threading works correctly here.
    """
    stripped = sql.strip().rstrip(";")
    allowed = user_ctx.get("allowed_tables") if user_ctx else None
    _validate_sql(stripped, allowed_tables=allowed)  # fail-fast before spawning the thread

    task_id = str(uuid.uuid4())

    with _engine_().connect() as conn:
        conn.execute(
            text("""
                INSERT INTO async_tasks (task_id, user_name, sql_text, status)
                VALUES (:tid, :name, :sql, 'pending')
            """),
            {
                "tid":  task_id,
                "name": user_ctx["full_name"] if user_ctx else "dev",
                "sql":  stripped[:2000],
            },
        )
        conn.commit()

    def _worker():
        t0 = time.monotonic()
        try:
            # Mark as running
            with _engine_().connect() as conn:
                conn.execute(
                    text("UPDATE async_tasks SET status='running' WHERE task_id=:tid"),
                    {"tid": task_id},
                )
                conn.commit()

            # Execute (skip cache for async — caller expects fresh results)
            result  = run_query(stripped, limit, user_ctx, use_cache=False)
            elapsed = int((time.monotonic() - t0) * 1000)

            with _engine_().connect() as conn:
                conn.execute(
                    text("""
                        UPDATE async_tasks
                        SET status='done', result_json=CAST(:res AS jsonb),
                            completed_at=NOW(), duration_ms=:ms
                        WHERE task_id=:tid
                    """),
                    {"res": _json.dumps(result, default=str), "ms": elapsed, "tid": task_id},
                )
                conn.commit()

        except Exception as e:
            with _engine_().connect() as conn:
                conn.execute(
                    text("UPDATE async_tasks SET status='error', error_msg=:err WHERE task_id=:tid"),
                    {"err": str(e)[:500], "tid": task_id},
                )
                conn.commit()

    threading.Thread(target=_worker, daemon=True).start()
    return task_id


def get_task_result(task_id: str, user_name: str = None) -> dict:
    if isinstance(user_name, dict):
        user_name = user_name.get("full_name")
    owner = user_name if user_name is not None else "dev"
    with _engine_().connect() as conn:
        row = conn.execute(
            text("""
                SELECT status, result_json, error_msg, duration_ms, created_at, completed_at
                FROM async_tasks WHERE task_id = :tid AND user_name = :uname
            """),
            {"tid": task_id, "uname": owner},
        ).fetchone()
    if not row:
        raise ValueError(f"Task '{task_id}' not found for user '{owner}'")
    status, result_json, error_msg, duration_ms, created_at, completed_at = row
    out = {"task_id": task_id, "status": status, "created_at": str(created_at)}
    if status == "done":
        out["result"]       = result_json
        out["duration_ms"]  = duration_ms
        out["completed_at"] = str(completed_at)
    elif status == "error":
        out["error"] = error_msg
    return out


def get_audit_log(limit: int = 20, user_name: str = None) -> dict:
    with _engine_().connect() as conn:
        if user_name:
            rows = conn.execute(text(
                "SELECT ts, user_name, user_team, row_count, duration_ms, "
                "LEFT(sql_text, 120) AS sql_preview "
                "FROM query_audit_log "
                "WHERE user_name = :name "
                "ORDER BY ts DESC LIMIT :limit"
            ), {"name": user_name, "limit": limit}).fetchall()
        else:
            rows = conn.execute(text(
                "SELECT ts, user_name, user_team, row_count, duration_ms, "
                "LEFT(sql_text, 120) AS sql_preview "
                "FROM query_audit_log "
                "ORDER BY ts DESC LIMIT :limit"
            ), {"limit": limit}).fetchall()
    cols = ["ts", "user_name", "user_team", "row_count", "duration_ms", "sql_preview"]
    return {"columns": cols, "rows": [dict(zip(cols, r)) for r in rows], "row_count": len(rows)}


# cache management

def get_cache_stats() -> dict:
    with _engine_().connect() as conn:
        row = conn.execute(text("""
            SELECT
                COUNT(*)                                          AS total_entries,
                COALESCE(SUM(hit_count), 0)                      AS total_hits,
                COUNT(*) FILTER (WHERE expires_at > NOW())       AS live_entries,
                COUNT(*) FILTER (WHERE expires_at <= NOW())      AS expired_entries
            FROM query_cache
        """)).fetchone()
    keys = ["total_entries", "total_hits", "live_entries", "expired_entries"]
    return dict(zip(keys, row))


def invalidate_cache() -> dict:
    with _engine_().connect() as conn:
        result  = conn.execute(text("DELETE FROM query_cache"))
        deleted = result.rowcount
        conn.commit()
    return {"deleted_entries": deleted, "message": "Cache cleared"}


# schema introspection via sqlalchemy inspect()

def get_tables(schema: str = "public") -> list[dict]:
    insp   = inspect(_engine_())
    tables = insp.get_table_names(schema=schema)
    views  = insp.get_view_names(schema=schema)
    return (
        [{"name": t, "type": "table", "schema": schema} for t in tables]
        + [{"name": v, "type": "view",  "schema": schema} for v in views]
    )


def get_columns(table_name: str, schema: str = "public") -> list[dict]:
    insp    = inspect(_engine_())
    pk_cols = {c for c in insp.get_pk_constraint(table_name, schema=schema).get("constrained_columns", [])}
    return [
        {
            "name":        c["name"],
            "type":        str(c["type"]),
            "nullable":    c.get("nullable", True),
            "primary_key": c["name"] in pk_cols,
            "default":     str(c["default"]) if c.get("default") is not None else None,
        }
        for c in insp.get_columns(table_name, schema=schema)
    ]


def get_explain(sql: str, analyze: bool = False, user_ctx: dict = None) -> list[dict]:
    stripped = sql.strip().rstrip(";")
    allowed = user_ctx.get("allowed_tables") if user_ctx else None
    _validate_sql(stripped, allowed_tables=allowed)
    prefix = "EXPLAIN (FORMAT JSON, ANALYZE)" if analyze else "EXPLAIN (FORMAT JSON)"
    with _engine_().connect() as conn:
        if user_ctx:
            _set_session_ctx(conn, user_ctx)
        result = conn.execute(text(f"{prefix} {stripped}"))
        plan   = result.fetchone()[0]
    return plan


def get_schemas() -> list[str]:
    with _engine_().connect() as conn:
        result = conn.execute(text(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name NOT IN ('pg_catalog', 'information_schema', 'pg_toast') "
            "ORDER BY schema_name"
        ))
        return [row[0] for row in result]


def get_indexes(table_name: str, schema: str = "public") -> list[dict]:
    insp = inspect(_engine_())
    return [
        {"name": idx["name"], "columns": idx["column_names"], "unique": idx["unique"]}
        for idx in insp.get_indexes(table_name, schema=schema)
    ]


def get_comments(table_name: str, schema: str = "public") -> dict:
    with _engine_().connect() as conn:
        tbl_comment = conn.execute(text(
            "SELECT obj_description(format(:schema || '.' || :table)::regclass)"
        ), {"schema": schema, "table": table_name}).scalar()

        rows = conn.execute(text("""
            SELECT
                c.column_name,
                col_description(
                    (quote_ident(:schema) || '.' || quote_ident(:table))::regclass,
                    c.ordinal_position
                ) AS comment
            FROM information_schema.columns c
            WHERE c.table_schema = :schema AND c.table_name = :table
            ORDER BY c.ordinal_position
        """), {"schema": schema, "table": table_name}).fetchall()

    return {
        "table_comment": tbl_comment,
        "columns": [{"column": r[0], "comment": r[1]} for r in rows],
    }
