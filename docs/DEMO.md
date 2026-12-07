# Demo Guide

This walks through the core features of the stack using live queries. Start the services first:

```bash
./start.sh
```

---

## Setup

Seed the database (first time only):

```bash
cd access-control  && uv run python seed_users.py   # creates users, prints API keys
cd ../semantic-mapper && uv run python seed_registry.py  # tags columns with concepts
cd ../mcp-server   && uv run python seed.py          # creates tables and loads 150 rows each
                      uv run python migrate_rls.py   # applies RLS policies
                      uv run python patch_analyst_rows.py  # adds named rows for analyst demo
```

Copy an API key from `seed_users.py` output into `mcp-server/.env`:

```
MCP_USER_API_KEY=<key>
```

---

## Demo Sequence

### 1. Check identity

```
whoami
```

Returns the current user's name, role, team, and the list of tables they can access.

---

### 2. List accessible tables

```
list_tables
```

An admin sees all 4 tables. A sales analyst sees only `sales_pipeline`.

---

### 3. Explore column semantics

```
table_info("sales_pipeline")
```

Shows column comments that map each column to its equivalent in other tables — e.g. `client_id` maps to `account_id` in marketing, `customer_ref` in support.

---

### 4. Discover JOIN paths

```
suggest_join("sales_pipeline", "marketing_campaigns")
```

Returns 6 join conditions — one per shared semantic concept — and a `sql_hint` with the most likely JOIN clause.

---

### 5. Compare a metric across teams

```
compare_metric("money")
```

Shows `deal_value` (sales), `spend` (marketing), and `amount` (finance) side by side — three column names, one concept, aggregated per table.

---

### 6. Run a query (RLS enforced)

```
query("SELECT client_id, rep_name, deal_value FROM sales_pipeline ORDER BY deal_value DESC LIMIT 10")
```

As admin: returns the top 10 deals from all 150 rows.
Switch to Grace Lin (sales analyst) and run the same query — returns only her 10 rows.

---

### 7. Access control in action

As a sales analyst, try to access a table outside your team:

```
describe_table("marketing_campaigns")
```

Returns: `PermissionError: 'marketing_campaigns' is not accessible for team=sales role=analyst`

The application layer blocks it before the query reaches the database. RLS would also block it at the database level if it got through.

---

## Users

| Username   | Name            | Team      | Role      |
|------------|-----------------|-----------|-----------|
| root       | Root Admin      | admin     | admin     |
| alice_d    | Alice Donovan   | sales     | director  |
| bob_r      | Bob Reyes       | finance   | director  |
| charlie_m  | Charlie Moss    | sales     | manager   |
| diana_k    | Diana Kim       | marketing | manager   |
| eve_p      | Eve Patel       | finance   | manager   |
| frank_o    | Frank Osei      | support   | manager   |
| grace_l    | Grace Lin       | sales     | analyst   |
| henry_b    | Henry Brooks    | marketing | analyst   |
| iris_n     | Iris Nguyen     | finance   | analyst   |
| jack_t     | Jack Torres     | support   | analyst   |
To switch users: edit `mcp-server/.env`, update `MCP_USER_API_KEY`, restart the MCP client.

---

## Semantic Mapper APIs

The Semantic Mapper runs independently at `http://localhost:8000`. You can query it directly:

```bash
# All registered concepts
curl http://localhost:8000/concepts

# All columns tagged with a concept
curl http://localhost:8000/concepts/money/columns

# JOIN path between two tables
curl "http://localhost:8000/join-path?from_table=sales_pipeline&to_table=marketing_campaigns"

# Full tag registry
curl http://localhost:8000/tags
```
