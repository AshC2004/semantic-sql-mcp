"""
Inserts demo rows for each analyst so RLS filtering is observable.
Each analyst gets 10 rows in their team's table.
Run once after seed.py.
"""
import os
import random
from datetime import date, timedelta
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import execute_values

load_dotenv()
random.seed(99)

CUSTOMERS = [f"C{str(i).zfill(4)}" for i in range(61, 80)]
PRODUCTS  = ["Atlas", "Beacon", "Cortex", "Drift"]
CHANNELS  = ["email", "paid_search", "social", "webinar", "partner"]
STAGES    = ["prospecting", "qualified", "proposal", "negotiation", "closed_won"]
SEVER     = ["low", "medium", "high", "critical"]
CATS      = ["headcount", "tooling", "travel", "infrastructure", "marketing"]
REGIONS   = ["North", "South", "East", "West", "Central"]


def rand_date():
    s = date(2024, 1, 1)
    return s + timedelta(days=random.randint(0, 364))


def main():
    url = os.environ.get("DATABASE_URL")
    conn = psycopg2.connect(url)
    cur = conn.cursor()

    # Grace Lin — sales analyst
    rows = [(random.choice(CUSTOMERS), "Grace Lin", random.choice(REGIONS),
             round(random.uniform(5000, 150000), 2), random.choice(STAGES),
             rand_date(), random.choice(PRODUCTS)) for _ in range(10)]
    execute_values(cur,
        "INSERT INTO sales_pipeline (client_id, rep_name, region, deal_value, stage, closed_date, product_line) VALUES %s",
        rows)
    print("Inserted 10 rows for Grace Lin (sales_pipeline)")

    # Henry Brooks — marketing analyst
    rows = [(random.choice(CUSTOMERS), "Henry Brooks", random.choice(REGIONS),
             round(random.uniform(500, 30000), 2), random.choice(CHANNELS),
             random.randint(5, 400), rand_date(), random.choice(PRODUCTS)) for _ in range(10)]
    execute_values(cur,
        "INSERT INTO marketing_campaigns (account_id, owner, territory, spend, channel, leads_generated, launch_date, product) VALUES %s",
        rows)
    print("Inserted 10 rows for Henry Brooks (marketing_campaigns)")

    # Iris Nash — finance analyst
    depts = ["Sales", "Marketing", "Engineering", "HR"]
    rows = [(random.choice(depts), "Iris Nguyen", random.choice(REGIONS),
             round(random.uniform(1000, 80000), 2), random.choice(CATS),
             f"2024-{str(random.randint(1,12)).zfill(2)}", random.choice(PRODUCTS)) for _ in range(10)]
    execute_values(cur,
        "INSERT INTO finance_budget (cost_center, approver, geo, amount, category, fiscal_period, business_unit) VALUES %s",
        rows)
    print("Inserted 10 rows for Iris Nguyen (finance_budget)")

    # Jack Torres — support analyst
    rows = [(random.choice(CUSTOMERS), "Jack Torres", random.choice(REGIONS),
             round(random.uniform(0.5, 72), 1), random.choice(SEVER),
             rand_date(), random.choice(PRODUCTS)) for _ in range(10)]
    execute_values(cur,
        "INSERT INTO support_tickets (customer_ref, assigned_to, location, resolution_hrs, severity, opened_date, product_area) VALUES %s",
        rows)
    print("Inserted 10 rows for Jack Torres (support_tickets)")

    conn.commit()
    cur.close()
    conn.close()
    print("\nDone. Analysts now have matching rows for RLS demo.")


if __name__ == "__main__":
    main()
