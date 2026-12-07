import hashlib
import os
import secrets
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

_engine = None

TEAM_TABLES = {
    "sales":     ["sales_pipeline"],
    "marketing": ["marketing_campaigns"],
    "finance":   ["finance_budget"],
    "support":   ["support_tickets"],
}

ALL_TABLES = ["sales_pipeline", "marketing_campaigns", "finance_budget", "support_tickets"]


def engine():
    global _engine
    if _engine is None:
        url = os.environ.get("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL not set")
        _engine = create_engine(url, poolclass=NullPool)
    return _engine


def setup():
    with engine().connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS ac_users (
                id        SERIAL PRIMARY KEY,
                username  VARCHAR(50)  UNIQUE NOT NULL,
                full_name VARCHAR(100) NOT NULL,
                team      VARCHAR(50)  NOT NULL,
                role      VARCHAR(20)  NOT NULL CHECK (role IN ('analyst', 'manager', 'director', 'admin')),
                api_key   VARCHAR(64)  UNIQUE NOT NULL
            )
        """))
        conn.commit()


def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def get_user_by_key(raw_key: str):
    key_hash = _hash_key(raw_key)
    with engine().connect() as conn:
        row = conn.execute(text(
            "SELECT id, username, full_name, team, role FROM ac_users WHERE api_key = :key_hash"
        ), {"key_hash": key_hash}).fetchone()
    if not row:
        return None
    return {"id": row[0], "username": row[1], "full_name": row[2], "team": row[3], "role": row[4]}


def allowed_tables(user: dict) -> list[str]:
    if user["role"] in ("director", "admin"):
        return ALL_TABLES
    return TEAM_TABLES.get(user["team"], [])


def can_access(user: dict, table: str) -> bool:
    return table in allowed_tables(user)


def get_all_users():
    with engine().connect() as conn:
        rows = conn.execute(text(
            "SELECT username, full_name, team, role FROM ac_users ORDER BY team, role"
        )).fetchall()
    return [{"username": r[0], "full_name": r[1], "team": r[2], "role": r[3]} for r in rows]


def create_user(username: str, full_name: str, team: str, role: str) -> str:
    key = secrets.token_hex(32)
    key_hash = _hash_key(key)
    with engine().connect() as conn:
        conn.execute(text("""
            INSERT INTO ac_users (username, full_name, team, role, api_key)
            VALUES (:username, :full_name, :team, :role, :key_hash)
            ON CONFLICT (username) DO UPDATE
                SET full_name = EXCLUDED.full_name,
                    team      = EXCLUDED.team,
                    role      = EXCLUDED.role,
                    api_key   = EXCLUDED.api_key
        """), {"username": username, "full_name": full_name, "team": team, "role": role, "key_hash": key_hash})
        conn.commit()
    return key
