"""Hardened Razorpay signature verification, webhook checks, and atomic idempotent fulfillment."""
import hashlib
import hmac
import logging

log = logging.getLogger(__name__)

PLAN_CATALOG = {
    "monthly": {"id": "monthly", "title": "Pro Monthly", "price": 149, "cycle": "monthly", "short": "30 days", "ai": 150, "plan_type": "Monthly"},
    "yearly": {"id": "yearly", "title": "Pro Yearly", "price": 799, "cycle": "yearly", "short": "365 days", "ai": 1500, "plan_type": "Yearly"},
    "lifetime": {"id": "lifetime", "title": "Lifetime Pro", "price": 1999, "cycle": "one_time", "short": "Lifetime", "ai": 99999, "plan_type": "Lifetime"},
}

PLAN_PRICES = {
    "monthly": {"monthly": 149, "yearly": 799},
    "pro_monthly": {"monthly": 149, "yearly": 799},
    "pro": {"monthly": 149, "yearly": 799},
    "yearly": {"yearly": 799, "monthly": 799},
    "pro_yearly": {"yearly": 799, "monthly": 799},
    "lifetime": {"monthly": 1999, "yearly": 1999, "one_time": 1999},
}

PLAN_AI_CREDITS = {
    "Monthly": 150,
    "Yearly": 1500,
    "Pro": 150,
    "Basic": 10,
    "Standard": 100,
    "Premium": 9999,
    "Lifetime": 99999,
}

PRO_PLAN_NAMES = {"monthly", "pro monthly", "pro_monthly", "yearly", "pro yearly", "pro_yearly", "pro", "standard", "premium", "lifetime"}
YEARLY_LIFETIME_PLANS = {"yearly", "pro yearly", "pro_yearly", "lifetime"}

FREE_ALLOWANCE = {"ai": 5, "dl_resume": 3, "dl_cover": 3}

TOPUP_PACKS = {
    "ai_25": {"id": "ai_25", "title": "25 AI Credits", "price": 39, "ai": 25, "downloads": 0, "kind": "ai"},
    "ai_100": {"id": "ai_100", "title": "100 AI Credits", "price": 129, "ai": 100, "downloads": 0, "kind": "ai"},
    "dl_resume_10": {"id": "dl_resume_10", "title": "10 Resume Downloads", "price": 29, "ai": 0, "downloads": 10, "kind": "download"},
    "dl_cover_10": {"id": "dl_cover_10", "title": "10 Cover Letter Downloads", "price": 19, "ai": 0, "downloads": 10, "kind": "download"},
}


def is_pro_plan(plan_name):
    return str(plan_name or "").strip().lower() in PRO_PLAN_NAMES


def is_yearly_or_lifetime_plan(plan_name):
    """Return True only for Yearly and Lifetime plans (excludes Free and Monthly)."""
    return str(plan_name or "").strip().lower() in YEARLY_LIFETIME_PLANS


def canonical_plan_name(plan_name, cycle="monthly"):
    """Normalize checkout/order plan identifiers to DB plan_type values ('Monthly', 'Yearly', 'Lifetime')."""
    p = str(plan_name or "").strip().lower()
    c = str(cycle or "monthly").strip().lower()
    if p == "lifetime":
        return "Lifetime"
    if p in ("yearly", "pro_yearly", "pro yearly") or (p in ("monthly", "pro", "pro_monthly") and c == "yearly"):
        return "Yearly"
    if p in ("monthly", "pro", "pro_monthly", "pro monthly"):
        return "Monthly"
    return p.capitalize()


def verify_payment_signature_strict(key_secret, razorpay_order_id, payment_id, signature):
    """Constant-time HMAC-SHA256 verification for Razorpay browser checkout callbacks."""
    if not (key_secret and razorpay_order_id and payment_id and signature):
        return False
    msg = f"{razorpay_order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(str(key_secret).encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(signature).strip())


def verify_webhook_signature_strict(webhook_secret, raw_body, signature):
    """Constant-time HMAC-SHA256 verification against raw Razorpay webhook bytes."""
    if not (webhook_secret and signature and raw_body is not None):
        return False
    if isinstance(raw_body, str):
        raw_body = raw_body.encode("utf-8")
    expected = hmac.new(str(webhook_secret).encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(signature).strip())


def expected_plan_amount_rupees(plan_name, cycle):
    plan_key = str(plan_name or "").strip().lower()
    cycle_key = str(cycle or "monthly").strip().lower()
    return PLAN_PRICES.get(plan_key, {}).get(cycle_key)


def _send_receipt_safe(cursor, user_id, tx_id, plan_label, amount, payment_id):
    try:
        from backend.services.receipt_service import send_receipt_after_fulfill
        send_receipt_after_fulfill(cursor, user_id, tx_id, plan_label, amount, payment_id, background=True)
    except Exception as exc:
        log.warning("Receipt email dispatch warning: %s", exc)


def fulfill_subscription_payment(conn, cursor, user_id, plan_name, cycle, expected_amount, payment_id):
    """Atomically activate plan & credits once per transaction_id. Returns True if newly fulfilled."""
    plan_cap = canonical_plan_name(plan_name, cycle)
    credits = PLAN_AI_CREDITS.get(plan_cap)
    if credits is None:
        raise ValueError("Invalid subscription plan")

    cursor.execute("SELECT id FROM transactions WHERE transaction_id = %s LIMIT 1 FOR UPDATE", (payment_id,))
    if cursor.fetchone():
        return False

    cursor.execute(
        """
        UPDATE users SET plan_type = %s, resume_limit = 9999, ai_credits = %s
        WHERE id = %s
        """,
        (plan_cap, credits, user_id),
    )
    cursor.execute(
        """
        INSERT INTO transactions (user_id, plan_name, amount, transaction_id, payment_method, status)
        VALUES (%s, %s, %s, %s, 'Razorpay', 'Success')
        """,
        (user_id, plan_cap, expected_amount, payment_id),
    )
    tx_id = getattr(cursor, "lastrowid", None) or 0

    try:
        cursor.execute("SELECT referred_by FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        referrer_id = u.get("referred_by") if isinstance(u, dict) else (u[0] if u else None)
        if referrer_id:
            cursor.execute(
                "UPDATE referrals SET has_purchased = 1 WHERE referrer_id = %s AND referee_id = %s",
                (referrer_id, user_id),
            )
            cursor.execute(
                """
                UPDATE users
                SET pro_reward_until = DATE_ADD(NOW(), INTERVAL 15 DAY),
                    ai_credits = COALESCE(ai_credits, 0) + 50,
                    resume_limit = 9999
                WHERE id = %s
                """,
                (referrer_id,),
            )
            for tpl in ("luxury", "creative", "bold"):
                cursor.execute(
                    """
                    INSERT IGNORE INTO user_purchases
                    (user_id, template_name, amount, access_type, purchase_date)
                    VALUES (%s, %s, 0, 'single', NOW())
                    """,
                    (referrer_id, tpl),
                )
    except Exception as ref_err:
        log.warning("Referral bonus skipped: %s", ref_err)

    conn.commit()
    _send_receipt_safe(cursor, user_id, tx_id, plan_cap, expected_amount, payment_id)
    return True


def fulfill_template_payment(conn, cursor, user_id, template_name, plan_type, final_price, payment_id):
    """Atomically unlock a single/lifetime template once per transaction_id. Returns True if newly fulfilled."""
    cursor.execute("SELECT id FROM transactions WHERE transaction_id = %s LIMIT 1 FOR UPDATE", (payment_id,))
    if cursor.fetchone():
        return False

    cursor.execute(
        """
        SELECT id FROM user_purchases
        WHERE user_id = %s AND LOWER(template_name) = %s AND access_type = %s
        LIMIT 1
        """,
        (user_id, template_name, plan_type),
    )
    if not cursor.fetchone():
        cursor.execute(
            """
            INSERT INTO user_purchases (user_id, template_name, amount, access_type, purchase_date)
            VALUES (%s, %s, %s, %s, NOW())
            """,
            (user_id, template_name, final_price, plan_type),
        )

    tpl_label = f"Template ({plan_type.title()}): {template_name.title()}"
    cursor.execute(
        """
        INSERT INTO transactions (user_id, plan_name, amount, transaction_id, payment_method, status)
        VALUES (%s, %s, %s, %s, 'Razorpay', 'Success')
        """,
        (user_id, tpl_label, final_price, payment_id),
    )
    tx_id = getattr(cursor, "lastrowid", None) or 0
    conn.commit()
    _send_receipt_safe(cursor, user_id, tx_id, tpl_label, final_price, payment_id)
    return True


def fulfill_pack_payment(conn, cursor, user_id, pack_id, expected_amount, payment_id):
    """Atomically grant AI credit / download top-up pack once per transaction_id. Returns True if newly fulfilled."""
    pack = TOPUP_PACKS.get(str(pack_id or "").strip().lower())
    if not pack:
        raise ValueError("Invalid top-up pack")

    cursor.execute("SELECT id FROM transactions WHERE transaction_id = %s LIMIT 1 FOR UPDATE", (payment_id,))
    if cursor.fetchone():
        return False

    cursor.execute(
        """
        UPDATE users
        SET ai_credits = COALESCE(ai_credits, 0) + %s,
            resume_limit = COALESCE(resume_limit, 0) + %s
        WHERE id = %s
        """,
        (int(pack["ai"]), int(pack["downloads"]), user_id),
    )
    pack_label = f"Top-Up: {pack['title']}"
    cursor.execute(
        """
        INSERT INTO transactions (user_id, plan_name, amount, transaction_id, payment_method, status)
        VALUES (%s, %s, %s, %s, 'Razorpay', 'Success')
        """,
        (user_id, pack_label, expected_amount, payment_id),
    )
    tx_id = getattr(cursor, "lastrowid", None) or 0
    conn.commit()
    _send_receipt_safe(cursor, user_id, tx_id, pack_label, expected_amount, payment_id)
    return True


def validate_payment_entity(payment_entity, order_id, expected_amount_paise, require_captured=False):
    """Verify Razorpay payment entity matches order, INR currency, amount, and valid paid state."""
    if not isinstance(payment_entity, dict):
        return False, "Missing payment record"
    if str(payment_entity.get("order_id") or "") != str(order_id or ""):
        return False, "Payment order mismatch"
    if str(payment_entity.get("currency") or "").upper() != "INR":
        return False, "Unsupported payment currency"
    try:
        paid_paise = int(payment_entity.get("amount", -1))
    except (TypeError, ValueError):
        return False, "Invalid payment amount"
    if paid_paise != int(expected_amount_paise):
        return False, "Payment amount mismatch"
    status = str(payment_entity.get("status") or "").strip().lower()
    allowed = ("captured",) if require_captured else ("captured", "authorized")
    if status not in allowed:
        return False, f"Payment not completed (status: {status or 'unknown'})"
    return True, ""
