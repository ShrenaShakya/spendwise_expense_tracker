
import sqlite3
from functools import wraps

from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
from db import get_connection

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return jsonify(error="Please log in."), 401
        return view(*args, **kwargs)
    return wrapped


def read_credentials():
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}

    username = str(data.get("username", "")).strip().lower()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    return username,email, password


@bp.post("/register")
def register():
    username, email, password = read_credentials()

    if not 3 <= len(username) <= 30:
        return jsonify(error="Username must be 3-30 characters."), 400

    if not email or "@" not in email:
        return jsonify(error="Enter a valid email address."), 400

    if len(password) < 8:
        return jsonify(error="Password must be at least 8 characters."), 400

    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO users (username, email, password_hash)
            VALUES (?, ?, ?)
            """,
            (username, email, generate_password_hash(password)),
        )
        conn.commit()

        session.clear()
        session["user_id"] = cur.lastrowid
        session["username"] = username

        return jsonify(username=username), 201

    except sqlite3.IntegrityError:
        return jsonify(error="Username or email already exists."), 409

    finally:
        conn.close()

@bp.post("/login")
def login():
    username, _, password = read_credentials()
    conn = get_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    finally:
        conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify(error="Wrong username or password."), 401

    session.clear()
    session["user_id"], session["username"] = user["id"], user["username"]
    return jsonify(username=username)


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
@login_required
def me():
    return jsonify(username=session["username"])

