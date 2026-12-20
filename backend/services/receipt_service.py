"""Purchase receipt builder, PDF generation, and Brevo email delivery."""
import base64
import html
import logging
import os
import threading
from datetime import datetime, timedelta

import requests

from backend.pdf.receipt_renderer import render_receipt

log = logging.getLogger(__name__)


def _parse_dt(val):
    if isinstance(val, datetime):
        return val
    if not val:
        return None
    s = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d %b %Y, %I:%M %p", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _fmt_date(val):
    dt = _parse_dt(val) or datetime.now()
    return dt.strftime("%d %b %Y").lstrip("0")


def _fmt_money(amount, currency="INR"):
    sym = "$" if str(currency or "INR").strip().upper() == "USD" else "\u20b9"
    try:
        amt = float(amount or 0)
    except (TypeError, ValueError):
        amt = 0.0
    if abs(amt - round(amt)) < 0.005:
        return f"{sym}{int(round(amt)):,}"
    return f"{sym}{amt:,.2f}"


def receipt_number(tx_row):
    """Deterministic human-readable receipt number for a transaction row."""
    tx_id = int(tx_row.get("id") or 0)
    dt = _parse_dt(tx_row.get("raw_created_at") or tx_row.get("created_at")) or datetime.now()
    if tx_row.get("is_demo") or tx_id >= 900000000:
        seq = max(1, tx_id - 900000000)
        return f"DEMO-{dt.year}-{seq:04d}"
    return f"ATS-{dt.year}-{tx_id:06d}"


def describe_purchase(plan_name):
    """Return descriptive feature bullets and optional validity date for a transaction item."""
    name = str(plan_name or "").strip()
    low = name.lower()
    valid_until = None
    now = datetime.now()

    if low == "monthly":
        valid_until = _fmt_date(now + timedelta(days=30))
        return [
            "Unlimited AI credits & ATS scoring checks",
            "All 20+ premium resume & cover letter templates unlocked",
            "AI Interview Prep simulator access included",
        ], valid_until
    if low == "yearly":
        valid_until = _fmt_date(now + timedelta(days=365))
        return [
            "Full 1-year unlimited Pro access",
            "All premium resume & cover letter templates + Interview Prep",
            "Unlimited PDF, Word, and Cloud backup exports",
        ], valid_until
    if low == "lifetime":
        return [
            "Permanent Lifetime Pro access — zero recurring renewals",
            "Every resume & cover letter template + AI Interview Prep forever",
            "Priority AI generations & unlimited downloads",
        ], None
    if low.startswith("top-up:"):
        item_label = name.split(":", 1)[1].strip()
        return [
            f"Instant credit top-up applied: {item_label}",
            "Added permanently to your account balance",
        ], None
    if low.startswith("template"):
        return [
            "Unlocked template design on your account",
            "Unlimited edits & PDF/Word exports for this design",
        ], None
    return ["Digital purchase on ATS Resume Pro"], None


def receipt_data_for_tx(tx_row, buyer_row):
    """Build dictionary expected by render_receipt()."""
    plan_name = tx_row.get("plan_name") or "ATS Resume Pro Purchase"
    lines, valid_until = describe_purchase(plan_name)
    method = str(tx_row.get("payment_method") or "Razorpay").strip()
    buyer_name = (buyer_row or {}).get("full_name") or (buyer_row or {}).get("name") or "Customer"
    buyer_email = (buyer_row or {}).get("email") or ""

    return {
        "business": {
            "name": os.getenv("BUSINESS_NAME", "ATS Resume Pro"),
            "address": os.getenv("BUSINESS_ADDRESS", ""),
            "gstin": os.getenv("BUSINESS_GSTIN", ""),
            "support": os.getenv("SUPPORT_EMAIL", "atsresumepro01@gmail.com"),
        },
        "number": receipt_number(tx_row),
        "paid_on": _fmt_date(tx_row.get("raw_created_at") or tx_row.get("created_at")),
        "buyer": {"name": buyer_name, "email": buyer_email},
        "title": plan_name,
        "lines": lines,
        "amount_text": _fmt_money(tx_row.get("amount"), tx_row.get("currency") or "INR"),
        "order_id": tx_row.get("id") or 0,
        "provider_label": method,
        "payment_id": tx_row.get("transaction_id") or "",
        "valid_until": valid_until,
    }


def receipt_pdf_for_tx(tx_row, buyer_row):
    """Generate raw PDF bytes for a paid transaction row."""
    return render_receipt(receipt_data_for_tx(tx_row, buyer_row))


def _dispatch_brevo_email(payload):
    api_key = os.getenv("BREVO_API_KEY")
    if not api_key:
        return False
    headers = {
        "accept": "application/json",
        "api-key": api_key,
        "content-type": "application/json",
    }
    try:
        res = requests.post("https://api.brevo.com/v3/smtp/email", json=payload, headers=headers, timeout=15)
        if res.status_code in (200, 201, 202):
            return True
        log.warning("Brevo receipt API error (%s): %s", res.status_code, res.text[:250])
    except Exception as exc:
        log.warning("Brevo receipt network error: %s", exc)
    return False


def send_receipt_after_fulfill(cursor, user_id, tx_id, plan_name, amount, payment_id, background=True, payment_method="Razorpay", currency="INR"):
    """Render receipt PDF and send payment confirmation + attached PDF via Brevo."""
    if not os.getenv("BREVO_API_KEY"):
        return False
    try:
        cursor.execute("SELECT full_name, email FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        if not u:
            return False
        buyer = {
            "full_name": u["full_name"] if isinstance(u, dict) else u[0],
            "email": u["email"] if isinstance(u, dict) else u[1],
        }
        if not buyer["email"]:
            return False

        tx_id_int = int(tx_id or 0)
        tx_row = {
            "id": tx_id_int,
            "plan_name": plan_name,
            "amount": amount,
            "currency": str(currency or "INR").strip().upper(),
            "transaction_id": payment_id,
            "payment_method": payment_method,
            "raw_created_at": datetime.now(),
            "is_demo": tx_id_int >= 900000000 or str(payment_method).lower().startswith("demo"),
        }
        d = receipt_data_for_tx(tx_row, buyer)
        pdf_bytes = render_receipt(d)

        site_url = os.getenv("SITE_URL", "https://atsresumepro.onrender.com").rstrip("/")
        billing_url = f"{site_url}/dashboard/billing"
        first = (buyer["full_name"] or "there").split()[0]
        support = d["business"]["support"]

        e = html.escape
        bullets = "".join(
            f"<li>{e(x)}</li>"
            for x in d["lines"] + ([f"Valid until {d['valid_until']}"] if d["valid_until"] else [])
        )
        html_body = (
            f'<div style="font-family:Arial,Helvetica,sans-serif;color:#171717;max-width:520px">'
            f'<h2 style="color:#0F766E;margin:0 0 12px">Thank you for your purchase</h2>'
            f'<p>Hi {e(first)}, here is your payment receipt from {e(d["business"]["name"])}.</p>'
            f'<table style="border-collapse:collapse;width:100%;margin:12px 0">'
            f'<tr><td style="padding:6px 0;color:#626262">Item</td><td style="padding:6px 0;text-align:right"><b>{e(d["title"])}</b></td></tr>'
            f'<tr><td style="padding:6px 0;color:#626262">Amount paid</td><td style="padding:6px 0;text-align:right"><b>{e(d["amount_text"])}</b></td></tr>'
            f'<tr><td style="padding:6px 0;color:#626262">Receipt number</td><td style="padding:6px 0;text-align:right">{e(d["number"])}</td></tr>'
            f'<tr><td style="padding:6px 0;color:#626262">Paid on</td><td style="padding:6px 0;text-align:right">{e(d["paid_on"])}</td></tr></table>'
            f'<p style="margin:16px 0 6px"><b>What you get</b></p>'
            f'<ul style="margin:0 0 16px;padding-left:20px">{bullets}</ul>'
            f'<p>Your receipt PDF is saved in your dashboard under <b>Billing</b> and attached to this email.</p>'
            f'<p><a href="{e(billing_url)}" style="display:inline-block;background:#0F766E;color:#fff;text-decoration:none;padding:12px 20px;border-radius:6px;font-weight:bold">Open Billing</a></p>'
            f'<p style="color:#626262;font-size:13px">Questions? Reply or write to {e(support)}.</p></div>'
        )
        payload = {
            "sender": {"name": d["business"]["name"], "email": support or "atsresumepro01@gmail.com"},
            "to": [{"email": buyer["email"], "name": buyer["full_name"]}],
            "subject": f"Payment received: {d['title']} (Receipt {d['number']})",
            "htmlContent": html_body,
            "attachment": [
                {
                    "name": f"Receipt_{d['number']}.pdf",
                    "content": base64.b64encode(pdf_bytes).decode("ascii"),
                }
            ],
        }

        if background:
            threading.Thread(
                target=_dispatch_brevo_email,
                args=(payload,),
                name="brevo-receipt-email",
                daemon=True,
            ).start()
            return True
        return _dispatch_brevo_email(payload)
    except Exception as exc:
        log.warning("Receipt generation/email skipped cleanly: %s", exc)
        return False
