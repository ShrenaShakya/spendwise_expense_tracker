import math
from datetime import date
from decimal import Decimal, InvalidOperation

import pandas as pd
from flask import Blueprint, jsonify, request, session

from auth import login_required
from db import get_connection

from ml.models import find_unusual, predict_next_month

bp = Blueprint("api", __name__, url_prefix="/api")

CATEGORIES = {
    "expense": ["Food", "Groceries", "Transport", "Rent", "Utilities",
                "Shopping", "Entertainment", "Health", "Education", "Other"],
    "income": ["Salary", "Freelance","Gift","Other"],            
}

METHODS = ["Cash", "Digital Wallet", "Debit Card","Credit Card", "Bank Transfer"]
PAGE_SIZE = 20

def valid_month(value):
    """True for strings like 2026-11."""
    try:
        value = str(value)
        return date.fromisoformat(value + "-01").strftime("%Y-%m") == value
    except (ValueError, TypeError):
        return False
    
def parse_budget(data):
    month = str(data.get("month", ""))
    if not valid_month(month):
        raise ValueError("Enter a valid month in YYYY-MM format.")

    category = data.get("category")
    if category != "Overall" and category not in CATEGORIES["expense"]:
        raise ValueError("Choose a valid expense category.")

    return month, category, to_paisa(data.get("amount"))

def month_spending(conn, month):
    """Expenses per category for one month, in rupees."""
    rows = conn.execute(
        "SELECT category, SUM(amount_paisa) AS total FROM transactions"
        " WHERE user_id = ? AND type = 'expense' AND substr(date, 1, 7) = ?"
        " GROUP BY category",
        (session["user_id"], month)
    ).fetchall()

    return {r["category"]: r["total"] / 100 for r in rows}


def latest_month(conn):
    """The newest month that has transactions."""
    row = conn.execute(
        "SELECT MAX(substr(date, 1, 7)) FROM transactions WHERE user_id = ?",
        (session["user_id"],)
    ).fetchone()

    return row[0] or date.today().strftime("%Y-%m")

def error(message, status=400):
    return jsonify(error=message), status

def to_paisa(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Enter a valid amount.") from None

    if not amount.is_finite() or not Decimal("0.01") <= amount <= Decimal("1000000000"):
        raise ValueError("Enter an amount between 0.01 and 1,000,000,000.")

    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Amount can have at most two decimal places.")

    return int(amount * 100)

def parse_transaction(data):
    """Check the JSON body and return values in database order."""
    kind = data.get("type")
    if kind not in ("income", "expense"):
        raise ValueError("Type must be income or expense.")
    if data.get("category") not in CATEGORIES[kind]:
        raise ValueError("Choose a valid category.")
    method = data.get("payment_method", "Cash")
    if method not in METHODS:
        raise ValueError("Choose a valid payment method.")
    try:
        day = date.fromisoformat(str(data.get("date", ""))).isoformat()
    except (ValueError, TypeError):
        raise ValueError("Enter a valid date (YYYY-MM-DD).") from None
    return (kind, to_paisa(data.get("amount")), data["category"],
            str(data.get("description", ""))[:200],
            str(data.get("merchant", ""))[:100], method, day)

def public(row):
    """Turn a database row into JSON-friendly data (paisa -> rupees)."""
    item = dict(row)
    item.pop("user_id")
    item["amount"] = item.pop("amount_paisa") / 100
    return item

def find_own(conn, tx_id):
    """A transaction, only if it belongs to the logged-in user."""
    return conn.execute(
        "SELECT * FROM transactions WHERE id = ? AND user_id = ?",
        (tx_id, session["user_id"])).fetchone()


@bp.get("/options")
@login_required
def options():
    return jsonify(categories=CATEGORIES, payment_methods=METHODS)


@bp.get("/transactions")
@login_required
def list_transactions():
    sql = "SELECT * FROM transactions WHERE user_id = ?"
    args = [session["user_id"]]

    for key in ("from", "to"):
        if request.args.get(key):
            try:
                parsed_date = date.fromisoformat(request.args[key])
                if parsed_date.isoformat() != request.args[key]:
                    return error(f"Invalid {key} date. Use YYYY-MM-DD.")

            except ValueError:
                return error(f"Invalid {key} date. Use YYYY-MM-DD.")

    for key, clause in (("type", "type = ?"), ("category", "category = ?"),
                        ("from", "date >= ?"), ("to", "date <= ?")):
        if request.args.get(key):
            sql += f" AND {clause}"
            args.append(request.args[key])

    search = request.args.get("q", "").strip()
    if search:
        sql += " AND (description LIKE ? OR merchant LIKE ? OR category LIKE ?)"
        args += [f"%{search}%"] * 3

    page = max(request.args.get("page", 1, type=int), 1)
    conn = get_connection()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", args).fetchone()[0]
        rows = conn.execute(
            sql + " ORDER BY date DESC, id DESC LIMIT ? OFFSET ?",
            args + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    finally:
        conn.close()
    return jsonify(items=[public(r) for r in rows], total=total, page=page,
                   pages=max(1, math.ceil(total / PAGE_SIZE)))


@bp.get("/transactions/<int:tx_id>")
@login_required
def get_transaction(tx_id):
    conn = get_connection()
    try:
        row = find_own(conn, tx_id)
    finally:
        conn.close()
    return jsonify(public(row)) if row else error("Transaction not found.", 404)


@bp.post("/transactions")
@login_required
def create_transaction():
    data = request.get_json(silent=True)
    try:
        values = parse_transaction(data if isinstance(data, dict) else {})
    except ValueError as exc:
        return error(str(exc))

    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO transactions (user_id, type, amount_paisa, category,"
            " description, merchant, payment_method, date) VALUES (?,?,?,?,?,?,?,?)",
            (session["user_id"], *values))
        conn.commit()
        row = find_own(conn, cur.lastrowid)
    finally:
        conn.close()
    return jsonify(public(row)), 201


@bp.put("/transactions/<int:tx_id>")
@login_required
def update_transaction(tx_id):
    data = request.get_json(silent=True)
    conn = get_connection()
    try:
        if not find_own(conn, tx_id):
            return error("Transaction not found.", 404)
        try:
            values = parse_transaction(data if isinstance(data, dict) else {})
        except ValueError as exc:
            return error(str(exc))
        conn.execute(
            "UPDATE transactions SET type=?, amount_paisa=?, category=?, description=?,"
            " merchant=?, payment_method=?, date=? WHERE id=?", (*values, tx_id))
        conn.commit()
        row = find_own(conn, tx_id)
    finally:
        conn.close()
    return jsonify(public(row))


@bp.delete("/transactions/<int:tx_id>")
@login_required
def delete_transaction(tx_id):
    conn = get_connection()
    try:
        if not find_own(conn, tx_id):
            return error("Transaction not found.", 404)
        conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify(ok=True)

# def month_spending(conn, month):
#     """Expenses per category for one month, in rupees."""
#     rows = conn.execute(
#         "SELECT category, SUM(amount_paisa) AS total FROM transactions"
#         " WHERE user_id = ? AND type = 'expense' AND substr(date, 1, 7) = ?"
#         " GROUP BY category", (session["user_id"], month)).fetchall()
#     return {r["category"]: r["total"] / 100 for r in rows}

# def latest_month(conn):
#     """The newest month that has transactions, e.g. 2026-11."""
#     row = conn.execute(
#         "SELECT MAX(substr(date, 1, 7)) FROM transactions WHERE user_id = ?",
#         (session["user_id"],)).fetchone()
#     return row[0] or date.today().strftime("%Y-%m")


@bp.get("/budgets")
@login_required
def get_budget():
    conn = get_connection()

    try:
        month = request.args.get("month") or latest_month(conn)

        if not valid_month(month):
            return error("Enter a valid month in YYYY-MM format.")

        spent = month_spending(conn, month)

        rows = conn.execute(
            """
            SELECT category, amount_paisa
            FROM budgets
            WHERE user_id = ? AND month = ?
            """,
            (session["user_id"], month)
        ).fetchall()

    finally:
        conn.close()

    total_spent = sum(spent.values())
    budgets = []

    for row in rows:
        amount = row["amount_paisa"] / 100

        used = (
            total_spent
            if row["category"] == "Overall"
            else spent.get(row["category"], 0)
        )

        budgets.append({
            "category": row["category"],
            "amount": amount,
            "spent": round(used, 2),
            "used_pct": round(used / amount * 100, 1)
        })

    budgets.sort(
        key=lambda b: (b["category"] != "Overall", -b["used_pct"])
    )

    return jsonify(month=month, budgets=budgets)


@bp.put("/budgets")
@login_required
def set_budget():
    data = request.get_json(silent=True)

    try:
        month, category, amount = parse_budget(
            data if isinstance(data, dict) else {}
        )
    except ValueError as exc:
        return error(str(exc))

    conn = get_connection()

    try:
        conn.execute(
            """
            INSERT INTO budgets
            (user_id, month, category, amount_paisa)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, month, category)
            DO UPDATE SET amount_paisa = excluded.amount_paisa
            """,
            (session["user_id"], month, category, amount)
        )

        conn.commit()

    finally:
        conn.close()

    return jsonify(
        month=month,
        category=category,
        budget=amount / 100
    )

@bp.delete("/budgets/<month>/<category>")
@login_required
def delete_budget(month, category):
    if not valid_month(month):
        return error("Enter a valid month in YYYY-MM format.")

    if category != "Overall" and category not in CATEGORIES["expense"]:
        return error("Invalid budget category.")

    conn = get_connection()

    try:
        cur = conn.execute(
            """
            DELETE FROM budgets
            WHERE user_id = ? AND month = ? AND category = ?
            """,
            (session["user_id"], month, category)
        )

        conn.commit()

    finally:
        conn.close()
        

    return (
        jsonify(ok=True)
        if cur.rowcount
        else error("Budget not found.", 404)
    )


def load_frame():
    """The logged-in user's transactions as a Pandas table."""
    conn = get_connection()
    try:
        df = pd.read_sql_query(
            "SELECT id, type, amount_paisa, category, description, date"
            " FROM transactions WHERE user_id = ?",
            conn, params=(session["user_id"],))
    finally:
        conn.close()

    df["date"] = pd.to_datetime(df["date"])
    df["amount"] = df["amount_paisa"] / 100
    df["month"] = df["date"].dt.strftime("%Y-%m")
    return df


def chosen_month(df):
    """Select the requested month or newest month with data."""
    month = request.args.get("month")
    if month:
        return month if valid_month(month) else None
    return df["month"].max() if not df.empty else date.today().strftime("%Y-%m")


def totals(df):
    sums = df.groupby("type")["amount"].sum()
    income = float(sums.get("income", 0))
    expense = float(sums.get("expense", 0))
    return {
        "income": round(income, 2),
        "expense": round(expense, 2),
        "balance": round(income - expense, 2)
    }


def monthly_series(df):
    """Income, expenses and % change in expenses for the last 12 months."""
    if df.empty:
        return []

    table = df.pivot_table(
        index="month", columns="type", values="amount",
        aggfunc="sum", fill_value=0
    )
    table = table.reindex(
        columns=["income", "expense"], fill_value=0
    ).sort_index()

    out, previous = [], None

    for month, row in table.tail(12).iterrows():
        change = (
            round((row["expense"] - previous) / previous * 100, 1)
            if previous else None
        )
        out.append({
            "month": month,
            "income": round(float(row["income"]), 2),
            "expense": round(float(row["expense"]), 2),
            "expense_change_pct": change
        })
        previous = row["expense"]

    return out


def category_totals(df, month):
    rows = df[(df["type"] == "expense") & (df["month"] == month)]
    sums = rows.groupby("category")["amount"].sum().sort_values(ascending=False)
    return [
        {"category": c, "amount": round(float(v), 2)}
        for c, v in sums.items()
    ]

@bp.get("/analytics/monthly")
@login_required
def analytics_monthly():
    return jsonify(monthly_series(load_frame()))


@bp.get("/analytics/categories")
@login_required
def analytics_categories():
    df = load_frame()
    month = chosen_month(df)

    if month is None:
        return error("Enter a valid month in YYYY-MM format.")

    return jsonify(month=month, categories=category_totals(df, month))


@bp.get("/dashboard")
@login_required
def dashboard():
    df = load_frame()
    month = chosen_month(df)

    if month is None:
        return error("Enter a valid month in YYYY-MM format.")

    recent = df.sort_values(
        ["date", "id"], ascending=False
    ).head(6)

    recent_items = [
        {
            "id": int(r.id),
            "type": r.type,
            "amount": r.amount,
            "category": r.category,
            "description": r.description,
            "date": r.date.strftime("%Y-%m-%d")
        }
        for r in recent.itertuples()
    ]

    return jsonify(
        month=month,
        months=sorted(df["month"].unique().tolist(), reverse=True),
        overall=totals(df),
        this_month=totals(df[df["month"] == month]),
        monthly=monthly_series(df),
        categories=category_totals(df, month),
        recent=recent_items
    )

@bp.get("/predictions")
@login_required
def predictions():
    df = load_frame()
    current = pd.Period(date.today(), freq="M")
    
    return jsonify(
        predict_next_month(df[df["type"] == "expense"], current)
        )

@bp.get("/anomalies")
@login_required
def anomalies():
    df = load_frame()

    return jsonify(
        find_unusual(df[df["type"] == "expense"])
        )

    
