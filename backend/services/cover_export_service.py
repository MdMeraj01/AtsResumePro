"""Cover letter as a Word file or plain text."""
from io import BytesIO

from backend.pdf.fonts import font_for
from backend.pdf.pdf_config import LEADING, SIZE_SCALE
from backend.pdf.style import tok
from backend.services.cover_letter_service import build_model
from backend.services.cover_template_service import get_spec
from backend.utils.rich_text import parse_blocks


def render_cover_txt(r):
    m = build_model(r)
    out = [x for x in (m["name"], m["title"], " | ".join(m["contact"])) if x]
    out += [""] + ([m["date"], ""] if m["date"] else [])
    out += m["to_lines"] + ([""] if m["to_lines"] else [])
    out += ([m["subject"], ""] if m["subject"] else []) + [m["salutation"], ""]
    n = 0
    for b in parse_blocks(m["body"]):
        text = "".join(t for t, *_ in b["runs"])
        if b["list"] == "ol":
            n += 1
            out.append(f"{n}. {text}")
        elif b["list"]:
            out.append(f"- {text}")
        else:
            n = 0
            out += [text, ""]
    out += ["", m["closing"], "", m["signature"]]
    return ("\n".join(out).strip() + "\n").encode("utf-8")


def render_cover_docx(r):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Emu, Inches, Mm, Pt, RGBColor

    d = r["design"]
    spec = get_spec(d["template"])
    font = font_for(d["font"])["docx"]
    k, lead = SIZE_SCALE[d["size"]], LEADING[d["spacing"]]
    model = build_model(r)
    H_, B = spec["header"], spec["body"]
    accent, ink, muted, gap = d["accent"], B["ink"], B["muted"], spec["gap"]
    body = B["size"] * k
    band = bool(H_.get("band"))
    al = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT,
          "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}
    rgb = lambda c: RGBColor.from_string(c[1:].upper())

    doc = Document()
    sect = doc.sections[0]
    sect.page_width, sect.page_height = Mm(210), Mm(297)
    M = Inches(0.9)
    sect.left_margin = sect.right_margin = Emu(0) if band else M
    sect.top_margin, sect.bottom_margin = (Emu(0) if band else Inches(0.75)), Inches(0.7)
    indent = M if band else Emu(0)

    st = doc.styles["Normal"]
    st.font.name, st.font.size = font, Pt(body)
    rf = st.element.get_or_add_rPr().get_or_add_rFonts()
    for attr in list(rf.attrib):
        del rf.attrib[attr]
    for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
        rf.set(qn(f"w:{attr}"), font)
    st.paragraph_format.space_after = Pt(0)
    st.paragraph_format.line_spacing = lead / 1.15

    def para(box, text="", size=body, bold=False, color=ink, a="left", before=0, after=0, ind=None):
        p = box.add_paragraph()
        p.alignment = al[a]
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
        ind = indent if ind is None else ind
        if ind:
            p.paragraph_format.left_indent = p.paragraph_format.right_indent = ind
        if text:
            run = p.add_run(text)
            run.bold = bold or None
            run.font.size, run.font.color.rgb = Pt(size), rgb(color)
        return p

    def rule(box, color, width_pt, ind=None):
        p = para(box, "", 1, before=4, after=2, ind=ind)
        p.add_run(" ").font.size = Pt(1)
        pbdr = OxmlElement("w:pBdr")
        b = OxmlElement("w:bottom")
        for key, val in (("val", "single"), ("sz", str(max(2, int(width_pt * 8)))), ("space", "1"), ("color", color[1:].upper())):
            b.set(qn(f"w:{key}"), val)
        pbdr.append(b)
        p._p.get_or_add_pPr().append(pbdr)

    def header(box, c_ink, c_muted, ind):
        align = H_["align"]
        if model["name"]:
            name = model["name"].upper() if H_["name_case"] == "upper" else model["name"]
            para(box, name, H_["name_size"] * k, H_["name_weight"] == "bold", tok(H_["name_color"], c_ink, c_muted, accent), align, after=2, ind=ind)
        if model["title"]:
            t = model["title"].upper() if H_["title_case"] == "upper" else model["title"]
            para(box, t, body * 1.05, False, tok(H_["title_color"], c_ink, c_muted, accent), align, after=2, ind=ind)
        mode = H_["contact"]
        if mode == "line" and model["contact"]:
            para(box, "  |  ".join(model["contact"]), body * 0.95, False, c_muted, align, ind=ind)
        elif mode in ("stack", "split"):
            for label, value in model["contact_items"]:
                para(box, f"{label}: {value}" if mode == "stack" else value, body * 0.95, False, c_muted,
                     "right" if mode == "split" else align, ind=ind)
        if H_.get("rule"):
            rule(box, tok(H_["rule"]["color"], c_ink, c_muted, accent), H_["rule"]["width"], ind)

    if band:
        b_ink = tok(H_["band_ink"], ink, muted, accent)
        tbl = doc.add_table(rows=1, cols=1)
        tbl.autofit = False
        cell = tbl.cell(0, 0)
        cell.width = sect.page_width
        tbl.columns[0].width = sect.page_width
        tcpr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear"), shd.set(qn("w:color"), "auto"), shd.set(qn("w:fill"), tok(H_["band"], ink, muted, accent)[1:].upper())
        tcpr.append(shd)
        mar = OxmlElement("w:tcMar")
        for side, val in (("top", Pt(30)), ("left", M), ("bottom", Pt(22)), ("right", M)):
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:w"), str(int(val / 635))), el.set(qn("w:type"), "dxa")
            mar.append(el)
        tcpr.append(mar)
        cell._tc.remove(cell.paragraphs[0]._p)
        header(cell, b_ink, b_ink, Emu(0))
        para(doc, "", 6)
    else:
        header(doc, ink, muted, Emu(0))
        para(doc, "", 8, after=gap)

    if model["date"]:
        para(doc, model["date"], body, color=muted, a="right" if spec["date_align"] == "right" else "left", after=gap)
    for idx, line in enumerate(model["to_lines"]):
        para(doc, line, body, bold=idx == 0)
    if model["to_lines"]:
        para(doc, "", body, after=gap * 0.5)
    if model["subject"]:
        para(doc, model["subject"], body, True, accent if spec["subject"]["style"] == "accent" else ink, after=gap * 0.8)
    para(doc, model["salutation"], body, after=gap * 0.7)
    n = 0
    for b in parse_blocks(model["body"]):
        if b["list"] == "ul":
            p = doc.add_paragraph(style="List Bullet")
        else:
            p = doc.add_paragraph()
        if indent:
            p.paragraph_format.left_indent = indent + (Inches(0.25) if b["list"] else Emu(0))
            p.paragraph_format.right_indent = indent
        if b["list"] == "ol":
            n += 1
            p.paragraph_format.left_indent = indent + Inches(0.25)
            p.paragraph_format.first_line_indent = Inches(-0.2)
            p.add_run(f"{n}. ").font.size = Pt(body)
        elif not b["list"]:
            n = 0
            p.paragraph_format.space_after = Pt(body * 0.85)
        p.alignment = al[b["align"]]
        for text, bold, italic, underline in b["runs"]:
            run = p.add_run(text)
            run.bold, run.italic, run.underline = bold or None, italic or None, underline or None
            run.font.size, run.font.color.rgb = Pt(body), rgb(ink)
    para(doc, model["closing"], body, before=gap * 0.5, after=gap * 2)
    if model["signature"]:
        para(doc, model["signature"], body, True)

    doc.core_properties.title = f"{model['name']} Cover Letter".strip()
    doc.core_properties.author = model["name"]
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
