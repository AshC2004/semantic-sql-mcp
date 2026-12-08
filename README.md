# MCP Enterprise Stack

[![tests](https://github.com/AshC2004/semantic-sql-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/AshC2004/semantic-sql-mcp/actions/workflows/tests.yml)

A three-microservice system that exposes a PostgreSQL data warehouse through the Model Context Protocol (MCP). Built to demonstrate enterprise-grade SQL access control, semantic column mapping, and query safety in a realistic multi-team data environment.

---

## What It Does

Most data warehouses have the same problem: the same concept has different column names across tables. Finance calls revenue `amount`. Marketing calls it `spend`. Sales calls it `deal_value`. Any tool trying to query across teams has to either hardcode those mappings or guess wrong.

This stack solves that with a concept registry — tag columns with semantic concepts at runtime, and any tool can discover JOIN paths automatically. On top of that, every query runs through Postgres Row-Level Security, so analysts only see their own rows regardless of what SQL they write.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                    MCP Client                        │
│              (any MCP-compatible tool)               │
└──────────────────────┬──────────────────────────────┘
                       │  MCP protocol (stdio)
                       ▼
┌─────────────────────────────────────────────────────┐
│                  mcp-server/                         │
│  FastMCP — 16 tools: query, explain, suggest_join,  │
│  compare_metric, query_async, cache_stats, ...       │
│  • _guard() + AST table check: app-layer access      │
│  • _validate_sql(): AST-based SQL validator          │
│  • _set_session_ctx(): stamps RLS identity           │
└───────────┬─────────────────────┬────────────────────┘
            │ HTTP                │ HTTP
            ▼                     ▼
┌───────────────────┐  ┌──────────────────────────────┐
│  access-control/  │  │       semantic-mapper/        │
│  FastAPI :8001    │  │       FastAPI :8000            │
│                   │  │                               │
│  SHA-256 key →    │  │  concept registry             │
│  identity + role  │  │  authenticated column tagging │
│  + allowed tables │  │  JOIN path discovery          │
└───────────────────┘  └──────────────────────────────┘
            │                     │
            └──────────┬──────────┘
                       ▼
        ┌──────────────────────────┐
        │      PostgreSQL          │
        │  Row-Level Security on   │
        │  the 4 business tables   │
        │  Internal system tables: │
        │    ac_users, column_tags │
        │    query_cache,          │
        │    query_audit_log,      │
        │    async_tasks           │
        └──────────────────────────┘
```

---

## Key Features

### Role-Based Access Control
- API key authentication via the Access Control service; keys are stored as SHA-256 hashes (`sha256(api_key)`) and printed only once at creation
- Four roles: `analyst`, `manager`, `director`, `admin`
- Team-scoped table access: sales team can't query marketing tables
- `_guard()` and `_validate_sql()` enforce `allowed_tables` across all tools (`query`, `query_async`, `explain`, `describe_table`, `table_info`, `suggest_join`) and hard-deny internal tables (`ac_users`, `query_cache`, `query_audit_log`, `async_tasks`, `column_tags`) regardless of role
- Dev mode requires an explicit `MCP_DEV_MODE=1` environment variable opt-in (an empty `MCP_USER_API_KEY` alone is rejected), and `whoami()` emits a loud warning when authentication is disabled

### PostgreSQL Row-Level Security
- RLS policies (`ENABLE` + `FORCE ROW LEVEL SECURITY`) on the 4 business tables (`sales_pipeline`, `marketing_campaigns`, `finance_budget`, `support_tickets`)
- Session variables (`app.user_role`, `app.user_team`, `app.user_name`) set per query
- Analysts see only their own rows; managers see their team; directors see all
- Transaction-local variables prevent session state leakage between connections

### Semantic Column Mapper
- Central registry of 6 semantic concepts: `customer`, `date`, `geography`, `money`, `person`, `product`
- Tag or untag any column with a concept via authenticated REST API (`X-Api-Key` verified against Access Control) — no schema migration needed
- `GET /join-path?from_table=X&to_table=Y` returns shared-concept JOIN conditions between two distinct tables in the same schema
- Self-join on `column_tags` makes the discovery query a single SQL statement

### SQL Safety
- AST-based validation via `sqlglot` before every `query`, `query_async`, and `explain` call
- Only single-statement `SELECT` and read-only CTEs (`WITH`) allowed — DDL, top-level DML, and data-modifying CTEs (`DELETE`, `INSERT`, `UPDATE`, `MERGE` anywhere in the AST) are rejected
- 13-function AST denylist (`pg_read_file`, `pg_read_binary_file`, `pg_ls_dir`, `lo_export`, `lo_import`, `pg_sleep`, `copy`, `set_config`, `current_setting`, `dblink`, `pg_terminate_backend`, `query_to_xml`, `pg_stat_file`) catches schema-qualified (`pg_catalog.*`) and case-variant function names that string matching misses
- Every table reference across main queries, CTEs, JOINs, and subqueries is checked against the user's `allowed_tables`, and internal tables are unconditionally blocked
### Query Infrastructure
- Result cache in Postgres (`query_cache` table) — keyed by normalized SQL + user identity, so RLS context is baked into the cache key
- Full audit log (`query_audit_log`) — every query stamped with user, team, row count, duration
- Async query execution with polling (`query_async` + `get_task_result`)
- `NullPool` — no connection pool in the app; use RDS Proxy externally for multi-instance deployments

---

## Project Structure

```
MCP_Project/
├── mcp-server/
│   ├── server.py          # FastMCP server — all 16 tool definitions
│   ├── db.py              # SQLAlchemy layer: validate, cache, RLS, audit
│   ├── pyproject.toml
│   └── .env.example
│
├── access-control/
│   ├── main.py            # FastAPI: /me, /verify, /check, /users
│   ├── db.py              # User store, SHA-256 API key lookup, table permission logic
│   ├── seed_users.py      # Seeds 11 demo users with generated API keys
│   ├── pyproject.toml
│   └── .env.example
│
├── semantic-mapper/
│   ├── main.py            # FastAPI: /concepts, /tags, /join-path, tag/untag
│   ├── db.py              # Concept registry + JOIN discovery query
│   ├── seed_registry.py   # Seeds 6 concepts and column tags for demo tables
│   ├── pyproject.toml
│   └── .env.example
│
├── start.sh               # Starts both microservices
└── docs/
    └── DEMO.md            # Demo walkthrough
```

---

## Setup

### Prerequisites
- PostgreSQL running locally
- [uv](https://github.com/astral-sh/uv) package manager
- A Postgres database named `mcp_project`

### 1. Create the database and users

```bash
psql postgres -c "CREATE DATABASE mcp_project;"
psql postgres -c "CREATE USER app_user;"
psql mcp_project -c "GRANT ALL ON SCHEMA public TO app_user;"
```

### 2. Configure environment variables

Copy the example files and set your database URL:

```bash
cp mcp-server/.env.example       mcp-server/.env
cp access-control/.env.example   access-control/.env
cp semantic-mapper/.env.example  semantic-mapper/.env
```

Edit each `.env` to match your Postgres connection string.

### 3. Install dependencies

```bash
cd mcp-server      && uv sync && cd ..
cd access-control  && uv sync && cd ..
cd semantic-mapper && uv sync && cd ..
```

### 4. Start the microservices

```bash
./start.sh
```

Services will be available at:
- Semantic Mapper: `http://localhost:8000` (Swagger: `/docs`)
- Access Control: `http://localhost:8001` (Swagger: `/docs`)

### 5. Seed the database

```bash
# Seed users and generate API keys
cd access-control && uv run python seed_users.py

# Seed semantic concept registry
cd ../semantic-mapper && uv run python seed_registry.py

# Seed business data + RLS policies
cd ../mcp-server
uv run python seed.py
uv run python migrate_rls.py
uv run python patch_analyst_rows.py  # sets rep_name for RLS filtering
```

### 6. Capture your API keys

API keys are printed once when `seed_users.py` (or `POST /users`) runs and stored as SHA-256 digests in `ac_users.api_key`.

```bash
# List all users (metadata only — plaintext keys are never stored):
curl -s http://localhost:8001/users -H "X-Api-Key: <admin_key>"
```

**Migrating an existing database from plaintext API keys:**
```sql
UPDATE ac_users SET api_key = encode(sha256(api_key::bytea), 'hex');
```

### 7. Configure the MCP server

Set `MCP_USER_API_KEY` in `mcp-server/.env` to the API key for the user you want to run as. Point your MCP client at `mcp-server/server.py`. (For local development without authentication, you must explicitly set `MCP_DEV_MODE=1`; `whoami()` will warn loudly that access control is disabled.)
---

## Demo Flow

The most effective demo shows the same SQL query returning different row counts depending on who's asking:

1. Set `MCP_USER_API_KEY` to the admin key → `query("SELECT count(*) FROM sales_pipeline")` → **160**
2. Switch to Grace Lin (sales analyst) → same query → **10**
3. Switch to Henry Brooks (marketing analyst) → `describe_table("sales_pipeline")` → **PermissionError**

See `docs/DEMO.md` for the full demo walkthrough.

---

## Tech Stack

- **[FastMCP](https://github.com/jlowin/fastmcp)** — MCP server framework
- **[FastAPI](https://fastapi.tiangolo.com/)** — REST microservices
- **[SQLAlchemy](https://www.sqlalchemy.org/)** — database layer (NullPool)
- **[sqlglot](https://github.com/tobymao/sqlglot)** — SQL AST parser for validation
- **PostgreSQL** — RLS, session variables, JSONB cache
- **[uv](https://github.com/astral-sh/uv)** — package management

---

## RLS Policy Structure

Each business table has a policy like:

```sql
CREATE POLICY rls_sales_pipeline ON sales_pipeline
  USING (
    current_setting('app.user_role', true) IN ('director', 'admin')
    OR (
      current_setting('app.user_role', true) = 'manager'
      AND current_setting('app.user_team', true) = 'sales'
    )
    OR (
      current_setting('app.user_role', true) = 'analyst'
      AND current_setting('app.user_team', true) = 'sales'
      AND rep_name = current_setting('app.user_name', true)
    )
  );
```

Session variables are set transaction-locally before every query — they cannot persist across connections.

---

## Extending the Stack

**Add a new table:**
1. Create and seed the table in Postgres
2. Add it to `TEAM_TABLES` in `access-control/db.py`
3. Tag its columns via `POST /columns/{table}/{column}/tag`
4. Add an RLS policy with `migrate_rls.py` or manually

**Add a new user:**
```bash
curl -X POST http://localhost:8001/users \
  -H "X-Api-Key: <admin_key>" \
  -H "Content-Type: application/json" \
  -d '{"username": "new_user", "full_name": "New User", "team": "sales", "role": "analyst"}'
```

**Add a new semantic concept:**
```bash
curl -X POST http://localhost:8000/columns/my_table/my_column/tag \
  -H "X-Api-Key: <api_key>" \
  -H "Content-Type: application/json" \
  -d '{"concept": "revenue"}'
```
