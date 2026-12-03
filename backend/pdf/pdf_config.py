"""Design options shared by the preview, PDF, Word and text exports."""
import re

from backend.pdf.fonts import BY_ID as FONT_BY_ID, DEFAULT_FONT

PAGE_MM = (210, 297)  # A4
MARGIN_IN = 0.6
SIZE_SCALE = {"sm": 0.92, "md": 1.0, "lg": 1.08}
LEADING = {"tight": 1.18, "normal": 1.3, "relaxed": 1.45}
DEFAULT_DESIGN = {"template": "classic", "accent": "#1D3557", "font": DEFAULT_FONT, "size": "md", "spacing": "normal"}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_design(d):
    from backend.services.template_service import all_specs
    d = d if isinstance(d, dict) else {}
    out = dict(DEFAULT_DESIGN)
    specs = all_specs()
    if d.get("template") in specs:
        out["template"] = d["template"]
    if isinstance(d.get("accent"), str) and _HEX.match(d["accent"]):
        out["accent"] = d["accent"]
    legacy = {"sans": "arial", "serif": "times"}  # saved resumes from the first builder version
    font = legacy.get(d.get("font"), d.get("font"))
    if font in FONT_BY_ID:
        out["font"] = font
    if d.get("size") in SIZE_SCALE:
        out["size"] = d["size"]
    if d.get("spacing") in LEADING:
        out["spacing"] = d["spacing"]
    return out
