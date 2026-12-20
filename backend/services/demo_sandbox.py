"""Ephemeral session-backed billing overlay for PAYMENTS_SANDBOX=1.

Allows end-to-end testing of plan upgrades, top-up packs, template unlocks,
PDF exports, downloadable Billing PDF receipts, and Brevo receipt emails
without writing any fake billing/plan rows to the database or Admin Panel.
"""
from datetime import datetime
import logging
import os

from flask import session

from backend.services.razorpay_security import (
    PLAN_AI_CREDITS,
    TOPUP_PACKS,
    canonical_plan_name,
    is_pro_plan,
)
from backend.services.receipt_service import (
    receipt_number,
    send_receipt_after_fulfill,
)

log = logging.getLogger(__name__)

DEMO_TX_ID_BASE = 900000000
_SESSION_KEY = "demo_billing"


def payments_sandbox_enabled():
    """True only when PAYMENTS_SANDBOX=1 is explicitly enabled in env."""
    return os.getenv("PAYMENTS_SANDBOX", "0").strip() == "1"


def _empty_state(user_id):
    return {
        "user_id": str(user_id),
        "plan_type": None,
        "ai_credits": None,
        "resume_limit": None,
        "extra_ai": 0,
        "extra_downloads": 0,
        "used_ai": 0,
        "used_downloads": 0,
        "templates": [],
        "orders": [],
        "next_tx_id": DEMO_TX_ID_BASE + 1,
    }


def _get_state(user_id, create=False):
    if not payments_sandbox_enabled() or not user_id:
        return None
    raw = session.get(_SESSION_KEY)
    uid_str = str(user_id)
    if isinstance(raw, dict) and str(raw.get("user_id")) == uid_str:
        return raw
    if not create:
        return None
    state = _empty_state(user_id)
    session[_SESSION_KEY] = state
    session.modified = True
    return state


def _append_order(state, user_id, item_label, amount, payment_id, currency="INR"):
    tx_id = int(state.get("next_tx_id") or (DEMO_TX_ID_BASE + 1))
    state["next_tx_id"] = tx_id + 1
    now = datetime.now()
    cur = "USD" if str(currency or "INR").strip().upper() == "USD" else "INR"
    order = {
        "id": tx_id,
        "user_id": int(user_id) if str(user_id).isdigit() else user_id,
        "plan_name": item_label,
        "amount": float(amount or 0),
        "currency": cur,
        "transaction_id": payment_id,
        "payment_method": "Demo Sandbox",
        "status": "Success",
        "raw_created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "created_at": now.strftime("%d %b %Y, %I:%M %p").lstrip("0"),
        "is_demo": True,
    }
    order["receipt_no"] = receipt_number(order)
    orders = list(state.get("orders") or [])
    orders.insert(0, order)
    state["orders"] = orders[:30]
    session[_SESSION_KEY] = state
    session.pop("cached_user_info", None)
    session.modified = True
    return order


def record_demo_subscription(user_id, plan_name, cycle, amount, payment_id, currency="INR"):
    plan_cap = canonical_plan_name(plan_name, cycle)
    credits = PLAN_AI_CREDITS.get(plan_cap)
    if credits is None:
        raise ValueError("Invalid subscription plan")
    state = _get_state(user_id, create=True)
    state["plan_type"] = plan_cap
    state["ai_credits"] = int(credits)
    state["resume_limit"] = 9999
    session["plan_type"] = plan_cap
    return _append_order(state, user_id, plan_cap, amount, payment_id, currency=currency)


def record_demo_pack(user_id, pack_id, amount, payment_id, currency="INR"):
    pack = TOPUP_PACKS.get(str(pack_id or "").strip().lower())
    if not pack:
        raise ValueError("Invalid top-up pack")
    state = _get_state(user_id, create=True)
    state["extra_ai"] = int(state.get("extra_ai") or 0) + int(pack.get("ai") or 0)
    state["extra_downloads"] = int(state.get("extra_downloads") or 0) + int(pack.get("downloads") or 0)
    return _append_order(state, user_id, f"Top-Up: {pack['title']}", amount, payment_id, currency=currency)


def record_demo_template(user_id, template_name, plan_type, amount, payment_id, currency="INR"):
    t_norm = str(template_name or "").strip().lower()
    access = str(plan_type or "single").strip().lower()
    state = _get_state(user_id, create=True)
    tpls = list(state.get("templates") or [])
    if not any(t.get("template_name") == t_norm and t.get("access_type") == access for t in tpls):
        tpls.insert(0, {
            "template_name": t_norm,
            "access_type": access,
            "purchase_date": datetime.now().strftime("%d %b %Y").lstrip("0"),
        })
    state["templates"] = tpls
    label = f"Template ({access.title()}): {t_norm.title()}"
    return _append_order(state, user_id, label, amount, payment_id, currency=currency)


def apply_demo_user_overlay(user_id, plan_type, ai_credits=None, resume_limit=None):
    """Overlay demo session plan/credits/downloads on top of DB values (read-only)."""
    eff_plan = plan_type or "Free"
    eff_ai = int(ai_credits or 0) if ai_credits is not None else 0
    eff_dl = int(resume_limit) if resume_limit is not None else 3

    state = _get_state(user_id, create=False)
    if not state:
        return eff_plan, eff_ai, eff_dl

    used_ai = int(state.get("used_ai") or 0)
    extra_ai = int(state.get("extra_ai") or 0)
    used_dl = int(state.get("used_downloads") or 0)
    extra_dl = int(state.get("extra_downloads") or 0)

    if state.get("plan_type"):
        eff_plan = state["plan_type"]
        base_ai = int(state["ai_credits"] if state.get("ai_credits") is not None else eff_ai)
        eff_ai = max(0, base_ai + extra_ai - used_ai)
        eff_dl = max(int(state.get("resume_limit") or 9999), eff_dl)
    else:
        eff_ai = max(0, eff_ai + extra_ai - used_ai)
        eff_dl = max(0, eff_dl + extra_dl - used_dl)

    return eff_plan, eff_ai, eff_dl


def demo_unlocked_template_names(user_id):
    state = _get_state(user_id, create=False)
    if not state:
        return set()
    return {
        str(t.get("template_name") or "").strip().lower()
        for t in (state.get("templates") or [])
        if t.get("template_name")
    }


def demo_purchased_template_rows(user_id):
    state = _get_state(user_id, create=False)
    if not state:
        return []
    return list(state.get("templates") or [])


def demo_orders_for_user(user_id):
    state = _get_state(user_id, create=False)
    if not state:
        return []
    return list(state.get("orders") or [])


def find_demo_order(user_id, tx_id):
    if int(tx_id or 0) <= DEMO_TX_ID_BASE:
        return None
    for order in demo_orders_for_user(user_id):
        if int(order.get("id") or 0) == int(tx_id):
            return dict(order)
    return None


def consume_demo_ai_credit(user_id, db_plan, db_credits):
    """Consume 1 AI credit from demo session when sandbox grant is active.

    Returns (handled, ok, new_remaining). If handled is False, caller uses DB logic.
    """
    state = _get_state(user_id, create=False)
    if not state:
        return False, False, None

    eff_plan, eff_ai, _ = apply_demo_user_overlay(user_id, db_plan, db_credits, 0)
    if str(eff_plan).strip().lower() == "lifetime":
        return True, True, "Unlimited"
    if state.get("plan_type") or int(state.get("extra_ai") or 0) > int(state.get("used_ai") or 0):
        if eff_ai <= 0:
            return True, False, 0
        state["used_ai"] = int(state.get("used_ai") or 0) + 1
        session[_SESSION_KEY] = state
        session.modified = True
        return True, True, max(0, eff_ai - 1)
    return False, False, None


def consume_demo_download(user_id, db_plan):
    """Record a download consumption in demo session if demo pack/plan applies.

    Returns True if session absorbed the consumption (skip DB UPDATE users), else False.
    """
    state = _get_state(user_id, create=False)
    if not state:
        return False
    eff_plan, _, _ = apply_demo_user_overlay(user_id, db_plan, 0, 0)
    if is_pro_plan(eff_plan):
        return True
    if int(state.get("extra_downloads") or 0) > int(state.get("used_downloads") or 0):
        state["used_downloads"] = int(state.get("used_downloads") or 0) + 1
        session[_SESSION_KEY] = state
        session.modified = True
        return True
    return False


def dispatch_demo_receipt_email(get_db_fn, get_cursor_fn, user_id, tx_row):
    """Best-effort read-only lookup of buyer email + Brevo receipt PDF email for demo order."""
    conn = None
    cursor = None
    try:
        conn = get_db_fn()
        cursor = get_cursor_fn(conn)
        send_receipt_after_fulfill(
            cursor,
            user_id,
            tx_row["id"],
            tx_row["plan_name"],
            tx_row["amount"],
            tx_row["transaction_id"],
            background=True,
            payment_method="Demo Sandbox",
            currency=tx_row.get("currency", "INR"),
        )
    except Exception as exc:
        log.warning("Demo receipt email skipped cleanly: %s", exc)
    finally:
        if cursor:
            try:
                cursor.close()
            except Exception:
                pass
        if conn:
            try:
                conn.close()
            except Exception:
                pass
