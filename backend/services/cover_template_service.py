"""Cover letter templates: one json file per template in templates/cover_templates/.
The same spec drives the browser preview, the PDF, the Word file and the gallery."""
import json
from pathlib import Path

from flask import current_app

from backend.services.template_service import _ID, _merge
from backend.pdf.fonts import BY_ID as FONT_BY_ID

DEFAULT_SPEC = {
    "premium": False, "price": 0, "price_usd": 0,
    "page_bg": None,
    "stripe": None,   # {"color": "accent", "width": pt}: a slim bar down the left edge
    "header": {"align": "left", "band": None, "band_ink": "white", "name_size": 22, "name_case": "none",
               "name_weight": "bold", "name_color": "ink", "title_case": "none", "title_color": "muted",
               "contact": "line", "rule": None},     # contact: line | stack | split (right-hand column)
    "body": {"size": 10.5, "ink": "#111111", "muted": "#444444"},
    "subject": {"style": "bold"},                    # bold | accent
    "date_align": "left",
    "gap": 12,
    "defaults": {"accent": "#1D3557", "font": "arial"},
}
PREVIEW_DIR = "images/cover-previews"
ORDER = ["classic", "modern", "professional", "minimal", "elegant", "executive", "creative", "simple"]


def _folder():
    return Path(current_app.root_path) / "templates" / current_app.config.get("COVER_TEMPLATE_DIR_NAME", "cover_templates")


def _load_all():
    specs = {}
    for f in sorted(_folder().glob("*.json")):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current_app.logger.warning("Skipping unreadable cover template %s", f.name)
            continue
        tid = raw.get("id") or f.stem
        if not _ID.match(tid):
            continue
        spec = _merge(DEFAULT_SPEC, raw)
        spec["id"], spec["name"], spec["description"] = tid, raw.get("name") or tid.title(), raw.get("description", "")
        if spec["defaults"].get("font") not in FONT_BY_ID:
            spec["defaults"]["font"] = "arial"
        preview = raw.get("preview") or f"{PREVIEW_DIR}/{tid}.webp"
        spec["preview"] = preview if (Path(current_app.root_path) / "static" / preview).exists() else None
        specs[tid] = spec
    return specs


_cache = {"stamp": None, "specs": {}}


def all_specs():
    folder = _folder()
    stamp = tuple(sorted((p.name, p.stat().st_mtime_ns) for p in folder.glob("*.json")))
    if _cache["stamp"] != stamp:
        _cache.update(stamp=stamp, specs=_load_all())
    return _cache["specs"]


def get_spec(template_id):
    specs = all_specs()
    return specs.get(template_id) or specs.get("classic") or next(iter(specs.values()))


def _ids():
    specs = all_specs()
    return [i for i in ORDER if i in specs] + sorted(i for i in specs if i not in ORDER)


def list_templates():
    from backend.services.razorpay_security import inr_to_default_usd
    specs = all_specs()
    return [{
        "id": i, "name": specs[i]["name"], "description": specs[i]["description"],
        "preview": specs[i]["preview"], "layout": "letter",
        "premium": bool(specs[i]["premium"]),
        "price": int(specs[i]["price"]),
        "price_usd": inr_to_default_usd(specs[i]["price"], specs[i].get("price_usd")),
    } for i in _ids()]


def browser_specs():
    from backend.services.razorpay_security import inr_to_default_usd
    specs = all_specs()
    keys = ("id", "name", "description", "premium", "price", "page_bg", "stripe", "header", "body", "subject", "date_align", "gap", "defaults")
    out = []
    for i in _ids():
        d = {k: specs[i][k] for k in keys}
        d["price_usd"] = inr_to_default_usd(specs[i]["price"], specs[i].get("price_usd"))
        out.append(d)
    return out
