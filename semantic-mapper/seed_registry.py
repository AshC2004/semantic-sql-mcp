from dotenv import load_dotenv
load_dotenv()

import db

CONCEPTS = [
    ("customer",  "A customer, client, or account entity."),
    ("person",    "The individual responsible for or assigned to a record."),
    ("geography", "A geographic segment such as region, territory, or location."),
    ("money",     "A monetary value such as revenue, spend, or budget."),
    ("product",   "A product, product line, or business unit."),
    ("date",      "A date or time period associated with the record."),
]

TAGS = [
    # sales_pipeline
    ("sales_pipeline", "client_id",    "customer"),
    ("sales_pipeline", "rep_name",     "person"),
    ("sales_pipeline", "region",       "geography"),
    ("sales_pipeline", "deal_value",   "money"),
    ("sales_pipeline", "product_line", "product"),
    ("sales_pipeline", "closed_date",  "date"),

    # marketing_campaigns
    ("marketing_campaigns", "account_id", "customer"),
    ("marketing_campaigns", "owner",      "person"),
    ("marketing_campaigns", "territory",  "geography"),
    ("marketing_campaigns", "spend",      "money"),
    ("marketing_campaigns", "product",    "product"),
    ("marketing_campaigns", "launch_date","date"),

    # finance_budget
    ("finance_budget", "cost_center",    "customer"),
    ("finance_budget", "approver",       "person"),
    ("finance_budget", "geo",            "geography"),
    ("finance_budget", "amount",         "money"),
    ("finance_budget", "business_unit",  "product"),
    ("finance_budget", "fiscal_period",  "date"),

    # support_tickets
    ("support_tickets", "customer_ref",  "customer"),
    ("support_tickets", "assigned_to",   "person"),
    ("support_tickets", "location",      "geography"),
    ("support_tickets", "product_area",  "product"),
    ("support_tickets", "opened_date",   "date"),
]


def main():
    db.setup()

    from sqlalchemy import text
    with db.engine().connect() as conn:
        for name, desc in CONCEPTS:
            conn.execute(text("""
                INSERT INTO semantic_concepts (name, description)
                VALUES (:name, :desc)
                ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description
            """), {"name": name, "desc": desc})
        conn.commit()

    for table, column, concept in TAGS:
        db.tag_column(table, column, concept)
        print(f"  tagged {table}.{column} -> {concept}")

    print(f"\nDone. {len(TAGS)} columns tagged across {len(CONCEPTS)} concepts.")


if __name__ == "__main__":
    main()
