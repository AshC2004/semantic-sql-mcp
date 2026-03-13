-- Migration: add query_audit_log table
-- Run as superuser: psql -d mcp_project -h /tmp -f add_audit_log.sql

CREATE TABLE IF NOT EXISTS query_audit_log (
    id          SERIAL PRIMARY KEY,
    ts          TIMESTAMPTZ DEFAULT NOW(),
    user_name   TEXT,
    user_role   TEXT,
    user_team   TEXT,
    sql_text    TEXT,
    row_count   INT,
    duration_ms INT
);

GRANT INSERT ON query_audit_log TO app_user;
GRANT SELECT ON query_audit_log TO app_user;
GRANT USAGE, SELECT ON SEQUENCE query_audit_log_id_seq TO app_user;
