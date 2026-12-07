from dotenv import load_dotenv
load_dotenv()

import db

USERS = [
    # username          full_name              team        role
    ("root",            "Root Admin",          "admin",    "admin"),
    ("alice_d",         "Alice Donovan",       "sales",    "director"),
    ("bob_r",           "Bob Reyes",           "finance",  "director"),
    ("charlie_m",       "Charlie Moss",        "sales",    "manager"),
    ("diana_k",         "Diana Kim",           "marketing","manager"),
    ("eve_p",           "Eve Patel",           "finance",  "manager"),
    ("frank_o",         "Frank Osei",          "support",  "manager"),
    ("grace_l",         "Grace Lin",           "sales",    "analyst"),
    ("henry_b",         "Henry Brooks",        "marketing","analyst"),
    ("iris_n",          "Iris Nguyen",         "finance",  "analyst"),
    ("jack_t",          "Jack Torres",         "support",  "analyst"),
]


def main():
    db.setup()
    print(f"\n{'Username':<16} {'Name':<22} {'Team':<12} {'Role':<10} API Key (printed once — SHA-256 hash stored)")
    print("-" * 105)

    for username, full_name, team, role in USERS:
        key = db.create_user(username, full_name, team, role)
        print(f"{username:<16} {full_name:<22} {team:<12} {role:<10} {key}")

    print("\nDone. Save these keys now — only SHA-256 hashes are stored in PostgreSQL.")
    print("Copy the API key for the user you want to test as into mcp-server/.env as MCP_USER_API_KEY.")


if __name__ == "__main__":
    main()
