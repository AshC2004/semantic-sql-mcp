"""
Sets up Postgres Row Level Security on all 4 tables.

IMPORTANT: RLS is bypassed for superusers. For RLS to actually enforce,
the DATABASE_URL must use a non-superuser role. Create one like this:

    CREATE ROLE app_user WITH LOGIN PASSWORD 'yourpassword' NOSUPERUSER NOCREATEDB NOCREATEROLE;
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_user;
    GRANT USAGE ON SCHEMA public TO app_user;

Then use: DATABASE_URL=postgresql://app_user:yourpassword@localhost:5432/mydb
"""
from dotenv import load_dotenv
load_dotenv()

import os
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

# Each table: which team owns it, which column holds the responsible person's name
TABLES = {
    "sales_pipeline":      {"team": "sales",     "person_col": "rep_name"},
    "marketing_campaigns": {"team": "marketing",  "person_col": "owner"},
    "finance_budget":      {"team": "finance",    "person_col": "approver"},
    "support_tickets":     {"team": "support",    "person_col": "assigned_to"},
}


def main():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL not set")

    engine = create_engine(url, poolclass=NullPool)

    with engine.connect() as conn:
        for table, cfg in TABLES.items():
            team       = cfg["team"]
            person_col = cfg["person_col"]

            print(f"Enabling RLS on {table}...")

            conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
            conn.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))

            conn.execute(text(f"DROP POLICY IF EXISTS {table}_policy ON {table}"))

            conn.execute(text(f"""
                CREATE POLICY {table}_policy ON {table}
                FOR SELECT
                USING (
                    current_setting('app.user_role', true) IN ('director', 'admin')
                    OR (
                        current_setting('app.user_team', true) = '{team}'
                        AND (
                            current_setting('app.user_role', true) = 'manager'
                            OR {person_col} = current_setting('app.user_name', true)
                        )
                    )
                )
            """))

        conn.commit()

    print("\nRLS policies applied.")
    print("Hierarchy enforced:")
    print("  admin / director -> all rows in allowed tables")
    print("  manager          -> all rows in their team's table")
    print("  analyst          -> only rows where person column = their full_name")


if __name__ == "__main__":
    main()
