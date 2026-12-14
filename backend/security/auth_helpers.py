"""Admin authentication decorators, password hashing, user status, and referral helpers."""
import hmac
import random
import re
import string
import time
from datetime import datetime
from functools import wraps
from flask import jsonify, session

from backend import config
from backend.database import connection as db
from backend.extensions import bcrypt


def generate_unique_referral_code():
    chars = string.ascii_uppercase + string.digits
    return "".join(random.choices(chars, k=7))


def is_pro_reward_active(user_data):
    if user_data.get("pro_reward_until"):
        return datetime.now() <= user_data["pro_reward_until"]
    return False


def _is_bcrypt_hash(value):
    return isinstance(value, str) and len(value) == 60 and value.startswith(("$2a$", "$2b$", "$2y$"))


def hash_admin_password(plain):
    return bcrypt.generate_password_hash(plain).decode("utf-8")


def verify_admin_password(stored, entered):
    """Returns (is_ok, needs_upgrade). Upgrades legacy plain-text rows after verified login."""
    stored = "" if stored is None else str(stored)
    entered = "" if entered is None else str(entered)
    if _is_bcrypt_hash(stored):
        try:
            return bcrypt.check_password_hash(stored, entered), False
        except ValueError:
            return False, False
    ok = hmac.compare_digest(stored.strip().encode("utf-8"), entered.strip().encode("utf-8"))
    return ok, ok


def clean_display_name(name, default="User"):
    """Sanitize OAuth profile names so HTML tags can never be injected."""
    cleaned = re.sub(r"[<>]", "", str(name or "")).strip()[:100]
    return cleaned or default


def is_user_blocked(status):
    return str(status or "").strip().lower() in config.BLOCKED_USER_STATUSES


def admin_required(super_only=False):
    """Protect /api/admin/* routes with periodic DB session verification."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            admin_id = session.get("admin_id")
            if not admin_id:
                return jsonify({"success": False, "error": "Unauthorized", "message": "Unauthorized"}), 401

            now = time.time()
            if now - session.get("admin_verified_at", 0) > 60:
                conn = None
                try:
                    conn = db.get_db_connection()
                    cur = conn.cursor()
                    cur.execute("SELECT role, status FROM admins WHERE id = %s", (admin_id,))
                    row = cur.fetchone()
                except Exception as e:
                    print(f"Admin verify error: {type(e).__name__}")
                    return jsonify({
                        "success": False,
                        "error": "Unavailable",
                        "message": "Could not verify admin session. Try again.",
                    }), 503
                finally:
                    if conn:
                        conn.close()
                if not row or str(row.get("status") or "").strip().lower() == "suspended":
                    for k in ("admin_id", "admin_name", "admin_role", "admin_verified_at"):
                        session.pop(k, None)
                    return jsonify({
                        "success": False,
                        "error": "Unauthorized",
                        "message": "Admin session expired. Please login again.",
                    }), 401
                session["admin_role"] = row.get("role") or "Admin"
                session["admin_verified_at"] = now

            if super_only and session.get("admin_role") != "Super Admin":
                return jsonify({
                    "success": False,
                    "error": "Forbidden",
                    "message": "Super Admin permission required.",
                }), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator
