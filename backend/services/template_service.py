"""Resume templates live in templates/resume_templates/<id>.json. One file = one template.
The same spec drives the browser preview, the PDF, the Word file and the gallery."""
import copy
import json
import re
from pathlib import Path

from flask import current_app

from backend.pdf.fonts import BY_ID as FONT_BY_ID

DEFAULT_SPEC = {
    "layout": {"type": "single", "side": "left", "width": 0.3, "sidebar_bg": "white", "sidebar_ink": "ink",
               "main_bg": None, "main_ink": "ink", "sidebar_sections": []},
    "page_bg": None,
    "premium": False, "price": 0, "price_usd": 0,
    "photo": None,  # {"shape": "circle"|"square", "size": pt or "fill", "where": "sidebar-top"|"header-left"|"header-right"}
    "header": {"align": "center", "band": None, "band_ink": "white", "name_size": 22, "name_case": "none",
               "name_weight": "bold", "name_color": "ink", "title_case": "none", "title_color": "muted",
               "title_italic": False, "contact": "line", "rule": None},
    "section": {"case": "upper", "size": 10.5, "color": "accent", "style": "rule", "rule_color": "accent",
                "rule_width": 0.75, "bar_bg": "#E5E7EB", "bar_italic": False, "titles": {}},
    "entry": {"dates": "right", "sub_color": "muted", "sub_italic": True, "head_color": "ink"},
    "skills": {"style": "lines", "columns": 2, "chip_bg": "#F1F3F5"},
    "body": {"size": 10, "ink": "#111111", "muted": "#444444"},
    "gap": 10,
    "defaults": {"accent": "#1D3557", "font": "arial"},
}
PREVIEW_DIR = "images/template-previews"
_ID = re.compile(r"^[a-z0-9_-]{1,40}$")


def _merge(base, extra):
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        out[k] = _merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def _folder():
    return Path(current_app.root_path) / "templates" / current_app.config.get("TEMPLATE_DIR_NAME", "resume_templates")


def _load_all():
    specs = {}
    for f in sorted(_folder().glob("*.json")):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current_app.logger.warning("Skipping unreadable template file %s", f.name)
            continue
        tid = raw.get("id") or f.stem
        if not _ID.match(tid):
            continue
        spec = _merge(DEFAULT_SPEC, raw)
        spec["id"], spec["name"] = tid, raw.get("name") or tid.title()
        spec["description"] = raw.get("description", "")
        if spec["defaults"].get("font") not in FONT_BY_ID:
            spec["defaults"]["font"] = "arial"
        preview = raw.get("preview") or f"{PREVIEW_DIR}/{tid}.webp"
        if str(preview).startswith(("http://", "https://")):
            spec["preview"] = str(preview)
        else:
            spec["preview"] = preview if (Path(current_app.root_path) / "static" / preview).exists() else None
        specs[tid] = spec
    return specs


_cache = {"stamp": None, "specs": {}}


def all_specs():
    """Specs by id. Reloaded when a file is added, changed or removed."""
    folder = _folder()
    stamp = tuple(sorted((p.name, p.stat().st_mtime_ns) for p in folder.glob("*.json")))
    if _cache["stamp"] != stamp:
        _cache.update(stamp=stamp, specs=_load_all())
    return _cache["specs"]


ORDER = ["default", "classic", "modern", "professional", "creative", "minimal", "clean", "compact", "bold", "infographic", "elegant", "emerald",
         "executive", "luxury", "stylish", "simple"]


def get_spec(template_id):
    specs = all_specs()
    return specs.get(template_id) or specs.get("classic") or next(iter(specs.values()))


def list_templates(query=None):
    from backend.services.razorpay_security import inr_to_default_usd
    specs = all_specs()
    ids = [i for i in ORDER if i in specs] + sorted(i for i in specs if i not in ORDER)
    items = [{
        "slug": i, "id": i, "name": specs[i]["name"], "description": specs[i]["description"],
        "preview": specs[i]["preview"], "layout": specs[i]["layout"]["type"],
        "photo": bool(specs[i]["photo"]), "premium": bool(specs[i]["premium"]),
        "price": int(specs[i]["price"]),
        "price_usd": inr_to_default_usd(specs[i]["price"], specs[i].get("price_usd")),
    } for i in ids]
    if query:
        q = query.strip().lower()
        items = [t for t in items if q in t["name"].lower() or q in t["description"].lower() or q in t["layout"]]
    return items


def browser_specs():
    """What the browser needs to draw each template, in gallery order."""
    from backend.services.razorpay_security import inr_to_default_usd
    specs = all_specs()
    ids = [i for i in ORDER if i in specs] + sorted(i for i in specs if i not in ORDER)
    keys = ("id", "name", "description", "layout", "page_bg", "photo", "premium", "price", "header", "section", "entry", "skills", "body", "gap", "defaults")
    out = []
    for i in ids:
        d = {k: specs[i][k] for k in keys}
        d["price_usd"] = inr_to_default_usd(specs[i]["price"], specs[i].get("price_usd"))
        out.append(d)
    return out
