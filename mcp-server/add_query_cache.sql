-- Migration: query_cache + async_tasks tables
-- Run as superuser: psql -d mcp_project -h /tmp -f add_query_cache.sql

CREATE TABLE IF NOT EXISTS query_cache (
    cache_key   TEXT PRIMARY KEY,
    sql_text    TEXT,
    result_json JSONB,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    expires_at  TIMESTAMPTZ,
    hit_count   INT DEFAULT 0
);
GRANT SELECT, INSERT, UPDATE ON query_cache TO app_user;

CREATE TABLE IF NOT EXISTS async_tasks (
    task_id      TEXT PRIMARY KEY,
    created_at   TIMESTAMPTZ DEFAULT NOW(),
    user_name    TEXT,
    sql_text     TEXT,
    status       TEXT DEFAULT 'pending',
    result_json  JSONB,
    error_msg    TEXT,
    completed_at TIMESTAMPTZ,
    duration_ms  INT
);
GRANT SELECT, INSERT, UPDATE ON async_tasks TO app_user;
