"""Fonts offered in the builder. The same .ttf files feed the browser preview, the PDF and the Word fallback name."""
from pathlib import Path

from flask import current_app

FONT_DIR_NAME = "fonts"


def _f(id, label, css, docx, generic, base, italic="Italic"):
    """base is the file prefix, e.g. LiberationSans -> LiberationSans-Regular.ttf"""
    return {"id": id, "label": label, "css": css, "docx": docx, "generic": generic,
            "files": {"r": f"{base}-Regular.ttf", "b": f"{base}-Bold.ttf", "i": f"{base}-{italic}.ttf",
                      "bi": f"{base}-Bold{italic}.ttf"}}


FONTS = [
    _f("arial", "Arial", "Arial", "Arial", "sans-serif", "LiberationSans"),
    _f("times", "Times New Roman", "Times New Roman", "Times New Roman", "serif", "LiberationSerif"),
    _f("calibri", "Calibri", "Calibri", "Calibri", "sans-serif", "Carlito"),
    _f("cambria", "Cambria", "Cambria", "Cambria", "serif", "Caladea"),
    _f("verdana", "Verdana", "Verdana", "Verdana", "sans-serif", "DejaVuSans", "Oblique"),
    _f("georgia", "Georgia", "Georgia", "Georgia", "serif", "DejaVuSerif"),
    _f("courier", "Courier New", "Courier New", "Courier New", "monospace", "LiberationMono"),
    _f("lora", "Lora", "Lora", "Lora", "serif", "Lora"),
    _f("plexserif", "IBM Plex Serif", "IBM Plex Serif", "IBM Plex Serif", "serif", "IBMPlexSerif"),
    _f("worksans", "Work Sans", "Work Sans", "Work Sans", "sans-serif", "WorkSans"),
    _f("instrument", "Instrument Sans", "Instrument Sans", "Instrument Sans", "sans-serif", "InstrumentSans"),
    _f("poppins", "Poppins", "Poppins", "Poppins", "sans-serif", "Poppins"),
]
# DejaVu Sans names its files Bold / BoldOblique, DejaVu Serif Bold / BoldItalic: fix the two odd ones
for _f_ in FONTS:
    if _f_["id"] == "verdana":
        _f_["files"] = {"r": "DejaVuSans.ttf", "b": "DejaVuSans-Bold.ttf", "i": "DejaVuSans-Oblique.ttf", "bi": "DejaVuSans-BoldOblique.ttf"}
    if _f_["id"] == "georgia":
        _f_["files"] = {"r": "DejaVuSerif.ttf", "b": "DejaVuSerif-Bold.ttf", "i": "DejaVuSerif-Italic.ttf", "bi": "DejaVuSerif-BoldItalic.ttf"}

BY_ID = {f["id"]: f for f in FONTS}
DEFAULT_FONT = "arial"
_registered = set()


def font_dir():
    try:
        return Path(current_app.root_path) / "static" / FONT_DIR_NAME
    except RuntimeError:
        return Path(__file__).resolve().parent.parent.parent / "static" / FONT_DIR_NAME


def font_for(font_id):
    return BY_ID.get(font_id) or BY_ID[DEFAULT_FONT]


def register_pdf_font(font_id):
    """Register the 4 faces with reportlab (once). Returns the family name to use in paragraph styles."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    f = font_for(font_id)
    if f["id"] not in _registered:
        names = {}
        for key, fname in f["files"].items():
            name = f["id"] if key == "r" else f"{f['id']}-{key}"
            pdfmetrics.registerFont(TTFont(name, str(font_dir() / fname)))
            names[key] = name
        pdfmetrics.registerFontFamily(f["id"], normal=names["r"], bold=names["b"], italic=names["i"], boldItalic=names["bi"])
        _registered.add(f["id"])
    return f["id"], f"{f['id']}-b", f"{f['id']}-i", f"{f['id']}-bi"


def css_faces():
    """@font-face rules for the browser preview."""
    out = []
    for f in FONTS:
        for key, weight, style in (("r", 400, "normal"), ("b", 700, "normal"), ("i", 400, "italic"), ("bi", 700, "italic")):
            out.append(f'@font-face{{font-family:"ats-{f["id"]}";font-weight:{weight};font-style:{style};font-display:swap;'
                       f'src:url("../fonts/{f["files"][key]}") format("truetype")}}')
    return "\n".join(out)


def public_list():
    return [{"id": f["id"], "label": f["label"], "stack": f'"ats-{f["id"]}","{f["css"]}",{f["generic"]}'} for f in FONTS]
