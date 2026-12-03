"""Cleans cover letter JSON from the browser and builds the document model used by every export."""
import re

from backend.pdf.fonts import BY_ID as FONT_BY_ID
from backend.pdf.pdf_config import DEFAULT_DESIGN, LEADING, SIZE_SCALE
from backend.services.cover_template_service import all_specs
from backend.utils.rich_text import sanitize_html

TONES = ("professional", "friendly", "confident")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _s(v, n=150):
    return " ".join(str(v or "").split())[:n]


def clean_cover_design(d):
    d = d if isinstance(d, dict) else {}
    out = dict(DEFAULT_DESIGN, template="classic")
    if d.get("template") in all_specs():
        out["template"] = d["template"]
    if isinstance(d.get("accent"), str) and _HEX.match(d["accent"]):
        out["accent"] = d["accent"]
    font = {"sans": "arial", "serif": "times"}.get(d.get("font"), d.get("font"))
    if font in FONT_BY_ID:
        out["font"] = font
    if d.get("size") in SIZE_SCALE:
        out["size"] = d["size"]
    if d.get("spacing") in LEADING:
        out["spacing"] = d["spacing"]
    return out


def clean_letter(d):
    d = d if isinstance(d, dict) else {}
    sec = lambda name: d.get(name) if isinstance(d.get(name), dict) else {}
    s, rc, job, ai = sec("sender"), sec("recipient"), sec("job"), sec("ai")
    return {
        "design": clean_cover_design(d.get("design")),
        "sender": {k: _s(s.get(k), 120) for k in ("name", "title", "email", "phone", "location", "linkedin")},
        "recipient": {k: _s(rc.get(k), 120) for k in ("manager", "company", "location")},
        "job": {"position": _s(job.get("position")), "description": str(job.get("description") or "")[:3000]},
        "date": _s(d.get("date"), 40),
        "subject": _s(d.get("subject")),
        "salutation": _s(d.get("salutation"), 100),
        "closing": _s(d.get("closing"), 60),
        "signature": _s(d.get("signature"), 100),
        "body": sanitize_html(d.get("body")),
        "ai": {"tone": ai.get("tone") if ai.get("tone") in TONES else "professional", "use_resume": bool(ai.get("use_resume", True))},
    }


def build_model(r):
    s, rc, job = r["sender"], r["recipient"], r["job"]
    manager = rc["manager"]
    to_lines = [x for x in (manager or ("Hiring Manager" if rc["company"] else ""), rc["company"], rc["location"]) if x]
    subject = r["subject"] or (f"Application for {job['position']}" if job["position"] else "")
    labeled = [("Email", s["email"]), ("Phone", s["phone"]), ("Location", s["location"]), ("LinkedIn", s["linkedin"])]
    return {
        "name": s["name"], "title": s["title"],
        "contact": [b for _, b in labeled if b], "contact_items": [(a, b) for a, b in labeled if b],
        "date": r["date"], "to_lines": to_lines, "subject": subject,
        "salutation": r["salutation"] or (f"Dear {manager}," if manager else "Dear Hiring Manager,"),
        "body": r["body"], "closing": r["closing"] or "Sincerely,", "signature": r["signature"] or s["name"],
    }
