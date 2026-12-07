import os
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

_engine = None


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
            CREATE TABLE IF NOT EXISTS semantic_concepts (
                id          SERIAL PRIMARY KEY,
                name        VARCHAR(50) UNIQUE NOT NULL,
                description TEXT
            );

            CREATE TABLE IF NOT EXISTS column_tags (
                id          SERIAL PRIMARY KEY,
                concept_id  INT NOT NULL REFERENCES semantic_concepts(id) ON DELETE CASCADE,
                schema_name VARCHAR(50)  NOT NULL DEFAULT 'public',
                table_name  VARCHAR(100) NOT NULL,
                column_name VARCHAR(100) NOT NULL,
                UNIQUE (schema_name, table_name, column_name)
            );
        """))
        conn.commit()


def get_concepts():
    with engine().connect() as conn:
        rows = conn.execute(text(
            "SELECT name, description FROM semantic_concepts ORDER BY name"
        )).fetchall()
    return [{"name": r[0], "description": r[1]} for r in rows]


def get_concept_columns(concept_name: str):
    with engine().connect() as conn:
        rows = conn.execute(text("""
            SELECT ct.schema_name, ct.table_name, ct.column_name
            FROM column_tags ct
            JOIN semantic_concepts sc ON sc.id = ct.concept_id
            WHERE sc.name = :name
            ORDER BY ct.table_name, ct.column_name
        """), {"name": concept_name}).fetchall()
    return [{"schema": r[0], "table": r[1], "column": r[2]} for r in rows]


def tag_column(table: str, column: str, concept: str, schema: str = "public"):
    with engine().connect() as conn:
        conn.execute(text("""
            INSERT INTO semantic_concepts (name) VALUES (:concept)
            ON CONFLICT (name) DO NOTHING
        """), {"concept": concept})

        conn.execute(text("""
            INSERT INTO column_tags (concept_id, schema_name, table_name, column_name)
            SELECT id, :schema, :table, :column
            FROM semantic_concepts WHERE name = :concept
            ON CONFLICT (schema_name, table_name, column_name) DO UPDATE
                SET concept_id = EXCLUDED.concept_id
        """), {"concept": concept, "schema": schema, "table": table, "column": column})

        conn.commit()


def untag_column(table: str, column: str, schema: str = "public"):
    with engine().connect() as conn:
        conn.execute(text("""
            DELETE FROM column_tags
            WHERE schema_name = :schema AND table_name = :table AND column_name = :column
        """), {"schema": schema, "table": table, "column": column})
        conn.commit()


def get_join_suggestions(from_table: str, to_table: str):
    if from_table == to_table:
        return []
    with engine().connect() as conn:
        rows = conn.execute(text("""
            SELECT
                sc.name AS concept,
                a.column_name AS from_column,
                b.column_name AS to_column
            FROM column_tags a
            JOIN column_tags b ON a.concept_id = b.concept_id
                              AND a.schema_name = b.schema_name
            JOIN semantic_concepts sc ON sc.id = a.concept_id
            WHERE a.table_name = :from_table
              AND b.table_name = :to_table
            ORDER BY sc.name
        """), {"from_table": from_table, "to_table": to_table}).fetchall()

    return [
        {
            "concept": r[0],
            "join_condition": f"{from_table}.{r[1]} = {to_table}.{r[2]}",
            "from_column": r[1],
            "to_column": r[2],
        }
        for r in rows
    ]


def all_tags():
    with engine().connect() as conn:
        rows = conn.execute(text("""
            SELECT sc.name, ct.schema_name, ct.table_name, ct.column_name
            FROM column_tags ct
            JOIN semantic_concepts sc ON sc.id = ct.concept_id
            ORDER BY sc.name, ct.table_name
        """)).fetchall()
    return [{"concept": r[0], "schema": r[1], "table": r[2], "column": r[3]} for r in rows]
