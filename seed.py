from pathlib import Path

import pandas as pd
from werkzeug.security import generate_password_hash

from db import get_connection, init_db

CSV_PATH = Path("dataset")/"spendwise.csv"
DEMO_PASSWORD = "demo1122" #demo account only


def seed():
    init_db()
    data = pd.read_csv(CSV_PATH)
    conn = get_connection()
    try:
        for username, rows in data.groupby("user_id"):
            exists = conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
            if exists:
                print(f"Skipping {username}, already loaded")
                continue

            user_id = conn.execute(
                "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                (username, f"{username}@example.com",
                 generate_password_hash(DEMO_PASSWORD))).lastrowid

            conn.executemany(
                "INSERT INTO transactions (user_id, type, amount_paisa, category,"
                " description, merchant, payment_method, date)"
                " VALUES (?,?,?,?,?,?,?,?)",
                [(user_id, r.transaction_type, round(r.amount_npr * 100), r.category,
                  r.description, r.merchant, r.payment_method, r.transaction_date)
                 for r in rows.itertuples()])
            print(f"Loaded {len(rows)} transactions for {username}")
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    seed()
    print(f"Done. Log in as demo_user_001@example.com with password {DEMO_PASSWORD}")
