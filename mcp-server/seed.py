import os
import random
from datetime import date, timedelta
from dotenv import load_dotenv
from faker import Faker
import psycopg2
from psycopg2.extras import execute_values

load_dotenv()
fake = Faker()
random.seed(42)
Faker.seed(42)

REGIONS    = ["North", "South", "East", "West", "Central"]
PRODUCTS   = ["Atlas", "Beacon", "Cortex", "Drift"]
CHANNELS   = ["email", "paid_search", "social", "webinar", "partner"]
STAGES     = ["prospecting", "qualified", "proposal", "negotiation", "closed_won", "closed_lost"]
SEVERITIES = ["low", "medium", "high", "critical"]
CATEGORIES = ["headcount", "tooling", "travel", "infrastructure", "marketing"]

PEOPLE = [fake.name() for _ in range(20)]
CUSTOMERS = [f"C{str(i).zfill(4)}" for i in range(1, 61)]

def rand_date(start="2024-01-01", end="2024-12-31"):
    s = date.fromisoformat(start)
    e = date.fromisoformat(end)
    return s + timedelta(days=random.randint(0, (e - s).days))


def sales_rows(n=150):
    rows = []
    for _ in range(n):
        rows.append((
            random.choice(CUSTOMERS),
            random.choice(PEOPLE),
            random.choice(REGIONS),
            round(random.uniform(5000, 250000), 2),
            random.choice(STAGES),
            rand_date(),
            random.choice(PRODUCTS),
        ))
    return rows


def marketing_rows(n=150):
    rows = []
    for _ in range(n):
        rows.append((
            random.choice(CUSTOMERS),
            random.choice(PEOPLE),
            random.choice(REGIONS),
            round(random.uniform(500, 50000), 2),
            random.choice(CHANNELS),
            random.randint(5, 500),
            rand_date(),
            random.choice(PRODUCTS),
        ))
    return rows


def finance_rows(n=150):
    depts = ["Sales", "Marketing", "Engineering", "HR", "Operations", "Legal"]
    rows = []
    for _ in range(n):
        period = f"2024-{str(random.randint(1, 12)).zfill(2)}"
        rows.append((
            random.choice(depts),
            random.choice(PEOPLE),
            random.choice(REGIONS),
            round(random.uniform(1000, 120000), 2),
            random.choice(CATEGORIES),
            period,
            random.choice(PRODUCTS),
        ))
    return rows


def support_rows(n=150):
    rows = []
    for _ in range(n):
        rows.append((
            random.choice(CUSTOMERS),
            random.choice(PEOPLE),
            random.choice(REGIONS),
            round(random.uniform(0.5, 72), 1),
            random.choice(SEVERITIES),
            rand_date(),
            random.choice(PRODUCTS),
        ))
    return rows


DDL = """
DROP TABLE IF EXISTS support_tickets, finance_budget, marketing_campaigns, sales_pipeline;

CREATE TABLE sales_pipeline (
    deal_id      SERIAL PRIMARY KEY,
    client_id    VARCHAR(10),
    rep_name     VARCHAR(100),
    region       VARCHAR(20),
    deal_value   NUMERIC(12, 2),
    stage        VARCHAR(30),
    closed_date  DATE,
    product_line VARCHAR(30)
);

CREATE TABLE marketing_campaigns (
    campaign_id     SERIAL PRIMARY KEY,
    account_id      VARCHAR(10),
    owner           VARCHAR(100),
    territory       VARCHAR(20),
    spend           NUMERIC(12, 2),
    channel         VARCHAR(30),
    leads_generated INT,
    launch_date     DATE,
    product         VARCHAR(30)
);

CREATE TABLE finance_budget (
    entry_id      SERIAL PRIMARY KEY,
    cost_center   VARCHAR(30),
    approver      VARCHAR(100),
    geo           VARCHAR(20),
    amount        NUMERIC(12, 2),
    category      VARCHAR(30),
    fiscal_period VARCHAR(7),
    business_unit VARCHAR(30)
);

CREATE TABLE support_tickets (
    ticket_id      SERIAL PRIMARY KEY,
    customer_ref   VARCHAR(10),
    assigned_to    VARCHAR(100),
    location       VARCHAR(20),
    resolution_hrs NUMERIC(6, 1),
    severity       VARCHAR(10),
    opened_date    DATE,
    product_area   VARCHAR(30)
);
"""

COMMENTS = """
COMMENT ON TABLE sales_pipeline IS 'Sales team deal tracking. Each row is one deal in the pipeline.';
COMMENT ON COLUMN sales_pipeline.client_id IS 'Customer identifier. Same entity as: account_id (marketing_campaigns), cost_center where applicable (finance_budget), customer_ref (support_tickets).';
COMMENT ON COLUMN sales_pipeline.rep_name IS 'Person responsible for the deal. Same concept as: owner (marketing_campaigns), approver (finance_budget), assigned_to (support_tickets).';
COMMENT ON COLUMN sales_pipeline.region IS 'Geographic segment. Same concept as: territory (marketing_campaigns), geo (finance_budget), location (support_tickets).';
COMMENT ON COLUMN sales_pipeline.deal_value IS 'Monetary value of the deal. Same concept as: spend (marketing_campaigns), amount (finance_budget).';
COMMENT ON COLUMN sales_pipeline.product_line IS 'Product being sold. Same concept as: product (marketing_campaigns), business_unit (finance_budget), product_area (support_tickets).';
COMMENT ON COLUMN sales_pipeline.closed_date IS 'Date the deal was closed or last updated. Same concept as: launch_date (marketing), fiscal_period (finance), opened_date (support).';

COMMENT ON TABLE marketing_campaigns IS 'Marketing campaign spend and performance data. Each row is one campaign run.';
COMMENT ON COLUMN marketing_campaigns.account_id IS 'Customer/account targeted. Same entity as: client_id (sales_pipeline), customer_ref (support_tickets).';
COMMENT ON COLUMN marketing_campaigns.owner IS 'Person who owns/manages the campaign. Same concept as: rep_name (sales_pipeline), approver (finance_budget), assigned_to (support_tickets).';
COMMENT ON COLUMN marketing_campaigns.territory IS 'Geographic segment. Same concept as: region (sales_pipeline), geo (finance_budget), location (support_tickets).';
COMMENT ON COLUMN marketing_campaigns.spend IS 'Budget spent on this campaign. Same concept as: deal_value (sales_pipeline), amount (finance_budget).';
COMMENT ON COLUMN marketing_campaigns.product IS 'Product this campaign promotes. Same concept as: product_line (sales_pipeline), business_unit (finance_budget), product_area (support_tickets).';

COMMENT ON TABLE finance_budget IS 'Finance budget and expense entries. Each row is one budget line item.';
COMMENT ON COLUMN finance_budget.cost_center IS 'Internal department being charged. Loosely maps to customer-like entities: client_id (sales), account_id (marketing), customer_ref (support).';
COMMENT ON COLUMN finance_budget.approver IS 'Person who approved the expense. Same concept as: rep_name (sales_pipeline), owner (marketing_campaigns), assigned_to (support_tickets).';
COMMENT ON COLUMN finance_budget.geo IS 'Geographic segment. Same concept as: region (sales_pipeline), territory (marketing_campaigns), location (support_tickets).';
COMMENT ON COLUMN finance_budget.amount IS 'Budget amount for this entry. Same concept as: deal_value (sales_pipeline), spend (marketing_campaigns).';
COMMENT ON COLUMN finance_budget.business_unit IS 'Business unit this expense belongs to. Same concept as: product_line (sales_pipeline), product (marketing_campaigns), product_area (support_tickets).';
COMMENT ON COLUMN finance_budget.fiscal_period IS 'Accounting period (YYYY-MM). Same concept as: closed_date (sales), launch_date (marketing), opened_date (support).';

COMMENT ON TABLE support_tickets IS 'Customer support ticket log. Each row is one support ticket.';
COMMENT ON COLUMN support_tickets.customer_ref IS 'Customer who raised the ticket. Same entity as: client_id (sales_pipeline), account_id (marketing_campaigns).';
COMMENT ON COLUMN support_tickets.assigned_to IS 'Agent handling the ticket. Same concept as: rep_name (sales_pipeline), owner (marketing_campaigns), approver (finance_budget).';
COMMENT ON COLUMN support_tickets.location IS 'Geographic segment. Same concept as: region (sales_pipeline), territory (marketing_campaigns), geo (finance_budget).';
COMMENT ON COLUMN support_tickets.product_area IS 'Product the ticket relates to. Same concept as: product_line (sales_pipeline), product (marketing_campaigns), business_unit (finance_budget).';
"""


def main():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL not set in .env")

    conn = psycopg2.connect(url)
    cur = conn.cursor()

    print("Creating tables...")
    cur.execute(DDL)

    print("Inserting sales_pipeline...")
    execute_values(cur,
        "INSERT INTO sales_pipeline (client_id, rep_name, region, deal_value, stage, closed_date, product_line) VALUES %s",
        sales_rows()
    )

    print("Inserting marketing_campaigns...")
    execute_values(cur,
        "INSERT INTO marketing_campaigns (account_id, owner, territory, spend, channel, leads_generated, launch_date, product) VALUES %s",
        marketing_rows()
    )

    print("Inserting finance_budget...")
    execute_values(cur,
        "INSERT INTO finance_budget (cost_center, approver, geo, amount, category, fiscal_period, business_unit) VALUES %s",
        finance_rows()
    )

    print("Inserting support_tickets...")
    execute_values(cur,
        "INSERT INTO support_tickets (customer_ref, assigned_to, location, resolution_hrs, severity, opened_date, product_area) VALUES %s",
        support_rows()
    )

    print("Writing schema comments...")
    cur.execute(COMMENTS)

    conn.commit()
    cur.close()
    conn.close()
    print("Done. 4 tables loaded with 150 rows each.")


if __name__ == "__main__":
    main()
