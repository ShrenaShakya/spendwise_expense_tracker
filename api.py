from decimal import Decimal, InvalidOperation
import math
from datetime import date

from flask import Blueprint, jsonify, request, session
from auth import login_required
from db import get_connection

bp = Blueprint("api", __name__, url_prefix="/api")

CATEGORIES = {
    "expense": ["Food", "Groceries", "Transport", "Rent", "Utilities",
                "Shopping", "Entertainment", "Health", "Education", "Other"],
    "income": ["Salary", "Freelance","Gift","Other"],            
}

METHODS = ["Cash", "Digital Wallet", "Debit Card","Credit Card", "Bank Transfer"]
PAGE_SIZE = 20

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
def create_transactions():
    sql = "SELECT * FROM transactions WHERE user_id = ?"
    args = [session["user_id"]]

    for key in ("from", "to"):
        if request.args.get(key):
            try:
                date.fromisoformat(request.args[key])
                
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

    
