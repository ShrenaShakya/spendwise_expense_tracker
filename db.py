import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "instance"/"spendwise.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK (type IN ('income', 'expense')),
    amount_paisa INTEGER NOT NULL CHECK (amount_paisa > 0),
    category TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    merchant TEXT NOT NULL DEFAULT '',
    payment_method TEXT NOT NULL DEFAULT 'Cash',
    date TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS budgets (
    user_id INTEGER NOT NULL REFERENCES users(id),
    month TEXT NOT NULL,
    category TEXT NOT NULL,
    amount_paisa INTEGER NOT NULL CHECK (amount_paisa > 0),
    PRIMARY KEY (user_id, month,category)
);

CREATE INDEX IF NOT EXISTS idx_transactions_user
ON transactions(user_id);

CREATE INDEX IF NOT EXISTS idx_transactions_date
ON transactions(user_id, date);
"""

def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn
# 5. Initialize database
def init_db():
    with get_connection() as conn:
        conn.executescript(SCHEMA)
        
# 6. Migrate budgets table
def migrate_budgets():
    conn = get_connection()

    try:
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(budgets)")
        }

        if "month" in columns:
            print("Budgets table already has a month column.")
            return

        conn.execute("ALTER TABLE budgets RENAME TO old_budgets")

        conn.execute("""
            CREATE TABLE budgets (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                month TEXT NOT NULL,
                category TEXT NOT NULL,
                amount_paisa INTEGER NOT NULL CHECK (amount_paisa > 0),
                PRIMARY KEY (user_id, month, category)
            )
        """)

        conn.execute("DROP TABLE old_budgets")
        conn.commit()

        print("Budgets table migration completed.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
        
        
# 7. Run database initialization and migration
if __name__ == "__main__":
    init_db()
    migrate_budgets()
    print("Database ready:", DB_PATH)
