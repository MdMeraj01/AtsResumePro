"""Cleans resume JSON from the browser and turns it into one document model used by every export."""
import re
import secrets

from backend.pdf.pdf_config import clean_design
from backend.utils.images import clean_photo
from backend.utils.rich_text import sanitize_html

MAX_ITEMS = 15


def _s(v, n=200):
    return " ".join(str(v or "").split())[:n]


def _id(v):
    v = re.sub(r"[^A-Za-z0-9_-]", "", str(v or ""))[:16]
    return v or secrets.token_hex(4)


def _items(value, fn):
    return [fn(x) for x in (value if isinstance(value, list) else [])[:MAX_ITEMS] if isinstance(x, dict)]


def clean_resume(d):
    d = d if isinstance(d, dict) else {}
    p = d.get("personal") if isinstance(d.get("personal"), dict) else {}
    return {
        "design": clean_design(d.get("design")),
        "personal": {**{k: _s(p.get(k), 120) for k in ("name", "title", "email", "phone", "location", "linkedin", "website")},
                     "summary": sanitize_html(p.get("summary")), "photo": clean_photo(p.get("photo"))},
        "experience": _items(d.get("experience"), lambda x: {
            "id": _id(x.get("id")), "title": _s(x.get("title")), "company": _s(x.get("company")),
            "location": _s(x.get("location")), "start": _s(x.get("start"), 30), "end": _s(x.get("end"), 30),
            "current": bool(x.get("current")), "desc": sanitize_html(x.get("desc"))}),
        "education": _items(d.get("education"), lambda x: {
            "id": _id(x.get("id")), "degree": _s(x.get("degree")), "school": _s(x.get("school")),
            "location": _s(x.get("location")), "start": _s(x.get("start"), 30), "end": _s(x.get("end"), 30),
            "cgpa": _s(x.get("cgpa"), 20), "percentage": _s(x.get("percentage"), 20),
            "desc": sanitize_html(x.get("desc"))}),
        "skills": _items(d.get("skills"), lambda x: {"id": _id(x.get("id")), "label": _s(x.get("label"), 60),
                                                    "items": _s(x.get("items"), 600)}),
        "projects": _items(d.get("projects"), lambda x: {
            "id": _id(x.get("id")), "name": _s(x.get("name")), "link": _s(x.get("link")), "tech": _s(x.get("tech"), 300),
            "desc": sanitize_html(x.get("desc"))}),
        "certs": _items(d.get("certs"), lambda x: {"id": _id(x.get("id")), "name": _s(x.get("name")),
                                                  "issuer": _s(x.get("issuer")), "year": _s(x.get("year"), 20)}),
        "languages": _s(d.get("languages"), 300),
        "additional": sanitize_html(d.get("additional")),
    }


def _dates(start, end, current):
    end = "Present" if current else end
    return " - ".join(x for x in (start, end) if x)


def _grades(cgpa, pct):
    if pct and re.fullmatch(r"[\d.]+", pct):
        pct += "%"
    return "  |  ".join(x for x in ((f"CGPA: {cgpa}" if cgpa else ""), (f"Percentage: {pct}" if pct else "")) if x)


def build_model(r):
    """Document model: name, title, contact list and ordered sections of rich / entry / line items."""
    p = r["personal"]
    sections = []
    if p["summary"]:
        sections.append({"key": "summary", "title": "Professional Summary", "items": [{"kind": "rich", "html": p["summary"]}]})
    items = [{"kind": "entry", "head": e["title"], "right": _dates(e["start"], e["end"], e["current"]),
              "sub": ", ".join(x for x in (e["company"], e["location"]) if x), "meta": "", "html": e["desc"]}
             for e in r["experience"] if e["title"] or e["company"]]
    if items:
        sections.append({"key": "experience", "title": "Work Experience", "items": items})
    items = [{"kind": "entry", "head": e["degree"], "right": _dates(e["start"], e["end"], False),
              "sub": ", ".join(x for x in (e["school"], e["location"]) if x),
              "meta": _grades(e["cgpa"], e["percentage"]), "html": e["desc"]}
             for e in r["education"] if e["degree"] or e["school"]]
    if items:
        sections.append({"key": "education", "title": "Education", "items": items})
    items = [{"kind": "line", "label": s["label"], "text": s["items"]} for s in r["skills"] if s["items"]]
    if items:
        sections.append({"key": "skills", "title": "Skills", "items": items})
    items = [{"kind": "entry", "head": e["name"], "right": e["link"],
              "sub": ("Technologies: " + e["tech"]) if e["tech"] else "", "meta": "", "html": e["desc"]}
             for e in r["projects"] if e["name"]]
    if items:
        sections.append({"key": "projects", "title": "Projects", "items": items})
    items = [{"kind": "line", "label": "", "text": " - ".join(x for x in (c["name"], c["issuer"]) if x) +
              (f" ({c['year']})" if c["year"] else "")} for c in r["certs"] if c["name"]]
    if items:
        sections.append({"key": "certs", "title": "Certifications", "items": items})
    if r["languages"]:
        sections.append({"key": "languages", "title": "Languages", "items": [{"kind": "line", "label": "", "text": r["languages"]}]})
    if r["additional"]:
        sections.append({"key": "additional", "title": "Additional Information", "items": [{"kind": "rich", "html": r["additional"]}]})
    labeled = [("Email", p["email"]), ("Phone", p["phone"]), ("Location", p["location"]),
               ("LinkedIn", p["linkedin"]), ("Website", p["website"])]
    items_c = [(a, b) for a, b in labeled if b]
    return {"name": p["name"], "title": p["title"], "contact": [b for _, b in items_c], "contact_items": items_c,
            "photo": p.get("photo", ""), "sections": sections}
