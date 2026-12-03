"""Word (.docx) and plain text exports. Layout, colors and headings come from the template spec."""
from io import BytesIO

from backend.pdf.fonts import font_for
from backend.pdf.pdf_config import LEADING, SIZE_SCALE
from backend.pdf.style import resolve, tok
from backend.services.resume_service import build_model
from backend.services.template_service import get_spec
from backend.utils.images import photo_bytes
from backend.utils.rich_text import parse_blocks


# ---------------------------------------------------------------- plain text
def render_txt(r):
    m = build_model(r)
    out = [x for x in (m["name"].upper(), m["title"], " | ".join(m["contact"])) if x]
    for sec in m["sections"]:
        out += ["", sec["title"].upper(), ""]
        for it in sec["items"]:
            if it["kind"] == "rich":
                out += _rich_lines(it["html"])
            elif it["kind"] == "line":
                out.append((f"{it['label']}: " if it["label"] else "") + it["text"])
            else:
                head = it["head"] + (f" ({it['right']})" if it["right"] else "")
                out.append(head)
                if it["sub"]:
                    out.append(it["sub"])
                if it.get("meta"):
                    out.append(it["meta"])
                out += _rich_lines(it["html"])
                out.append("")
    return ("\n".join(out).strip() + "\n").encode("utf-8")


def _rich_lines(value):
    lines, n = [], 0
    for b in parse_blocks(value):
        text = "".join(t for t, *_ in b["runs"])
        if b["list"] == "ol":
            n += 1
            lines.append(f"{n}. {text}")
        else:
            n = 0
            lines.append(f"- {text}" if b["list"] else text)
    return lines


# ---------------------------------------------------------------- Word
def render_docx(r):
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Emu, Inches, Mm, Pt, RGBColor

    d = r["design"]
    spec = get_spec(d["template"])
    font = font_for(d["font"])["docx"]
    k, lead = SIZE_SCALE[d["size"]], LEADING[d["spacing"]]
    C = resolve(spec, d["accent"])
    model = build_model(r)
    H_, SEC, ENT, SK = spec["header"], spec["section"], spec["entry"], spec["skills"]
    body = spec["body"]["size"] * k
    gap = spec["gap"]
    side = spec["layout"]["type"] == "sidebar"
    bleed = side or bool(H_.get("band"))
    align = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
             "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}

    doc = Document()
    sect = doc.sections[0]
    sect.page_width, sect.page_height = Mm(210), Mm(297)
    M = Inches(0.6)
    sect.left_margin = sect.right_margin = Emu(0) if bleed else M
    sect.top_margin = Emu(0) if side else Inches(0.55)
    sect.bottom_margin = Emu(0) if side else Inches(0.55)
    page_w = sect.page_width
    PH = spec.get("photo")
    pdata = photo_bytes(model["photo"]) if (PH and model.get("photo")) else b""

    def add_photo(box, size_emu, al="left"):
        """A picture paragraph. Circle photos get an ellipse crop (the picture is square)."""
        p = box.add_paragraph()
        p.alignment = align[al]
        run = p.add_run()
        run.add_picture(BytesIO(pdata), width=Emu(int(size_emu)))
        if PH["shape"] == "circle":
            for geom in run._r.xpath(".//pic:spPr/a:prstGeom"):
                geom.set("prst", "ellipse")
        p.paragraph_format.space_after = Pt(8)
        return p

    for style_name in ("Normal", "List Bullet"):
        st = doc.styles[style_name]
        st.font.name, st.font.size = font, Pt(body)
        rf = st.element.get_or_add_rPr().get_or_add_rFonts()
        for attr in list(rf.attrib):
            del rf.attrib[attr]
        for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
            rf.set(qn(f"w:{attr}"), font)
        st.paragraph_format.space_after = Pt(0)
        st.paragraph_format.line_spacing = lead / 1.15

    def rgb(hexcolor):
        return RGBColor.from_string(hexcolor[1:].upper())

    def shade(el_pr, fill):
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear"), shd.set(qn("w:color"), "auto"), shd.set(qn("w:fill"), fill[1:].upper())
        el_pr.append(shd)

    def border_bottom(p, color, width_pt):
        pbdr = OxmlElement("w:pBdr")
        b = OxmlElement("w:bottom")
        for key, val in (("val", "single"), ("sz", str(max(2, int(width_pt * 8)))), ("space", "1"), ("color", color[1:].upper())):
            b.set(qn(f"w:{key}"), val)
        pbdr.append(b)
        p._p.get_or_add_pPr().append(pbdr)

    def para(box, text="", size=body, bold=False, italic=False, color="#111111", al="left", before=0, after=0, indent=0):
        p = box.add_paragraph()
        p.alignment = align[al]
        pf = p.paragraph_format
        pf.space_before, pf.space_after = Pt(before), Pt(after)
        if indent:
            pf.left_indent = pf.right_indent = indent
        if text:
            run = p.add_run(text)
            run.bold, run.italic = bold or None, italic or None
            run.font.size, run.font.color.rgb = Pt(size), rgb(color)
        return p

    def runs(p, items, color, size=body):
        for text, b, i, u in items:
            run = p.add_run(text)
            run.bold, run.italic, run.underline = b or None, i or None, u or None
            run.font.size, run.font.color.rgb = Pt(size), rgb(color)

    def rich(box, value, c, indent):
        n = 0
        for b in parse_blocks(value):
            if b["list"] == "ul":
                p = box.add_paragraph(style="List Bullet")
                if indent:
                    p.paragraph_format.right_indent = indent
            else:
                p = box.add_paragraph()
                if indent:
                    p.paragraph_format.left_indent = indent
                    p.paragraph_format.right_indent = indent
                if b["list"] == "ol":
                    n += 1
                    p.paragraph_format.left_indent = (indent or Emu(0)) + Inches(0.25)
                    p.paragraph_format.first_line_indent = Inches(-0.2)
                    rn = p.add_run(f"{n}. ")
                    rn.font.size, rn.font.color.rgb = Pt(body), rgb(c["ink"])
                else:
                    n = 0
            if b["list"] == "ul" and indent:
                p.paragraph_format.left_indent = indent + Inches(0.25)
            p.alignment = align[b["align"]]
            runs(p, b["runs"], c["ink"])

    def heading(box, sec, c, indent, first=False):
        title = SEC["titles"].get(sec["key"], sec["title"])
        text = title.upper() if SEC["case"] == "upper" else title
        size, st = SEC["size"] * k, SEC["style"]
        before = 0 if first else gap
        p = para(box, text, size, True, color=c["head"], before=before, after=3, indent=indent)
        p.paragraph_format.keep_with_next = True
        if st == "bar":
            p.runs[0].italic = bool(SEC["bar_italic"]) or None
            shade(p._p.get_or_add_pPr(), SEC["bar_bg"])
        elif st == "rule":
            border_bottom(p, c["rule"], SEC["rule_width"])
        elif st == "short":
            line = para(box, "", 1, indent=indent, after=4)
            line.paragraph_format.right_indent = Emu(max(0, int(box_width(box) - Pt(28) - (indent or 0))))  # narrow rule
            r_ = line.add_run(" ")
            r_.font.size = Pt(1)
            border_bottom(line, c["rule"], SEC["rule_width"])
            p.paragraph_format.space_after = Pt(1)
        return p

    widths = {}

    def box_width(box):
        return widths.get(id(box), page_w - 2 * M)

    def entry(box, it, c, indent):
        head_col = tok(ENT["head_color"], c["ink"], c["muted"], c["accent"])
        sub_col = tok(ENT["sub_color"], c["ink"], c["muted"], c["accent"])
        p = para(box, indent=indent)
        p.paragraph_format.keep_with_next = True
        hr = p.add_run(it["head"])
        hr.bold = True
        hr.font.size, hr.font.color.rgb = Pt(body), rgb(head_col)
        if ENT["dates"] == "right" and it["right"]:
            p.paragraph_format.tab_stops.add_tab_stop(Emu(int((indent or 0) + box_width(box))), WD_TAB_ALIGNMENT.RIGHT)
            r2 = p.add_run("\t" + it["right"])
            r2.font.size, r2.font.color.rgb = Pt(body), rgb(c["muted"])
        elif it["right"]:
            para(box, it["right"], body, italic=True, color=c["muted"], indent=indent).paragraph_format.keep_with_next = True
        if it["sub"]:
            sp = para(box, it["sub"], body, italic=bool(ENT["sub_italic"]), color=sub_col, indent=indent)
            sp.paragraph_format.keep_with_next = bool(it["html"] or it.get("meta"))
        if it.get("meta"):
            para(box, it["meta"], body, color=c["muted"], indent=indent).paragraph_format.keep_with_next = bool(it["html"])
        rich(box, it["html"], c, indent)
        para(box, after=2, size=body * 0.5, indent=indent)

    def set_cell_margins(cell, top=0, left=0, bottom=0, right=0):
        tcpr = cell._tc.get_or_add_tcPr()
        mar = OxmlElement("w:tcMar")
        for side_, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
            el = OxmlElement(f"w:{side_}")
            el.set(qn("w:w"), str(int(val / 635))), el.set(qn("w:type"), "dxa")
            mar.append(el)
        tcpr.append(mar)

    def cell_fill(cell, fill):
        shade(cell._tc.get_or_add_tcPr(), fill)

    def table_no_borders(tbl):
        tblpr = tbl._tbl.tblPr
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            el = OxmlElement(f"w:{edge}")
            el.set(qn("w:val"), "nil")
            borders.append(el)
        tblpr.append(borders)

    def new_table(box_doc, rows, cols, widths_emu, indent=0):
        tbl = box_doc.add_table(rows=rows, cols=cols)
        tbl.autofit = False
        tbl.alignment = WD_TABLE_ALIGNMENT.LEFT
        table_no_borders(tbl)
        for ci, wd in enumerate(widths_emu):
            tbl.columns[ci].width = Emu(int(wd))  # the table grid (LibreOffice and Word both read it)
            for cell in tbl.columns[ci].cells:
                cell.width = Emu(int(wd))
        if indent:
            ind = OxmlElement("w:tblInd")
            ind.set(qn("w:w"), str(int(indent / 635))), ind.set(qn("w:type"), "dxa")
            tbl._tbl.tblPr.append(ind)
        return tbl

    def skills(box, it, c, indent):
        if SK["style"] != "columns":
            p = para(box, indent=indent, after=1)
            if it["label"]:
                p.add_run(f"{it['label']}: ").bold = True
            run = p.add_run(it["text"])
            run.font.color.rgb = rgb(c["ink"])
            return
        if it["label"]:
            para(box, it["label"], body, True, color=c["ink"], indent=indent, after=2)
        words = [x.strip() for x in it["text"].split(",") if x.strip()]
        n = max(1, int(SK["columns"]))
        rows = [words[i:i + n] + [""] * (n - len(words[i:i + n])) for i in range(0, len(words), n)]
        total = box_width(box)
        tbl = new_table(doc if box is doc else box, len(rows), n, [total / n] * n, indent=indent or 0) if box is doc else \
            box.add_table(rows=len(rows), cols=n)
        if box is not doc:
            tbl.autofit = False
            table_no_borders(tbl)
        chip = SK.get("chip_bg")
        for ri, row in enumerate(rows):
            for ci, x in enumerate(row):
                cell = tbl.cell(ri, ci)
                cell.width = Emu(int(total / n))
                cp = cell.paragraphs[0]
                cp.alignment = align["center" if chip else "left"]
                if x:
                    run = cp.add_run(x)
                    run.font.size, run.font.color.rgb = Pt(body * 0.95), rgb(c["ink"])
                    if chip:
                        cell_fill(cell, chip)
                set_cell_margins(cell, Pt(2), Pt(4), Pt(2), Pt(4))
        if chip:
            tblpr = tbl._tbl.tblPr
            for old in tblpr.findall(qn("w:tblBorders")):
                tblpr.remove(old)
            borders = OxmlElement("w:tblBorders")
            for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
                el = OxmlElement(f"w:{edge}")
                el.set(qn("w:val"), "single"), el.set(qn("w:sz"), "18"), el.set(qn("w:color"), (c.get("bg") or "#FFFFFF")[1:].upper())
                borders.append(el)
            tblpr.append(borders)
        para(box, after=2, size=body * 0.5, indent=indent)

    def section(box, sec, c, indent, first=False):
        heading(box, sec, c, indent, first)
        for it in sec["items"]:
            if it["kind"] == "rich":
                rich(box, it["html"], c, indent)
            elif it["kind"] == "line":
                if sec["key"] == "skills":
                    skills(box, it, c, indent)
                else:
                    p = para(box, indent=indent, after=1)
                    if it["label"]:
                        p.add_run(f"{it['label']}: ").bold = True
                    p.add_run(it["text"]).font.color.rgb = rgb(c["ink"])
            else:
                entry(box, it, c, indent)

    def contact_block(box, c, indent, first=True):
        if not model["contact_items"]:
            return
        heading(box, {"key": "contact", "title": "Contact"}, c, indent, first)
        for label, value in model["contact_items"]:
            para(box, label, body * 0.92, True, color=c["ink"], indent=indent)
            para(box, value, body, color=c["ink"], indent=indent, after=4)

    def header(box, c, indent):
        al = H_["align"]
        if model["name"]:
            name = model["name"].upper() if H_["name_case"] == "upper" else model["name"]
            para(box, name, H_["name_size"] * k, H_["name_weight"] == "bold", color=tok(H_["name_color"], c["ink"], c["muted"], c["accent"]),
                 al=al, after=2, indent=indent)
        if model["title"]:
            t = model["title"].upper() if H_["title_case"] == "upper" else model["title"]
            para(box, t, body * 1.1, italic=bool(H_["title_italic"]), color=tok(H_["title_color"], c["ink"], c["muted"], c["accent"]),
                 al=al, after=2, indent=indent)
        mode = H_["contact"]
        if mode == "line" and model["contact"]:
            para(box, "  |  ".join(model["contact"]), body * 0.95, color=c["muted"], al=al, indent=indent)
        elif mode == "stack":
            for label, value in model["contact_items"]:
                p = para(box, indent=indent, al=al)
                a = p.add_run(f"{label}: ")
                a.bold, a.font.size, a.font.color.rgb = True, Pt(body * 0.95), rgb(c["muted"])
                b = p.add_run(value)
                b.font.size, b.font.color.rgb = Pt(body * 0.95), rgb(c["muted"])
        elif mode == "row" and model["contact_items"]:
            p = para(box, indent=indent, al=al)
            for idx, (label, value) in enumerate(model["contact_items"]):
                a = p.add_run(("     " if idx else "") + f"{label}: ")
                a.bold, a.font.size, a.font.color.rgb = True, Pt(body * 0.95), rgb(c["accent"])
                b = p.add_run(value)
                b.font.size, b.font.color.rgb = Pt(body * 0.95), rgb(c["muted"])
        if H_.get("rule"):
            rc = tok(H_["rule"]["color"], c["ink"], c["muted"], c["accent"])
            line = para(box, "", 1, indent=indent, before=3, after=2)
            line.add_run(" ").font.size = Pt(1)
            border_bottom(line, rc, H_["rule"]["width"])

    sections = model["sections"]
    if side:
        lay = spec["layout"]
        sw = int(page_w * lay["width"])
        mw = int(page_w - sw)
        left = lay["side"] == "left"
        tbl = new_table(doc, 1, 2, [sw, mw] if left else [mw, sw])
        s_cell, m_cell = (tbl.cell(0, 0), tbl.cell(0, 1)) if left else (tbl.cell(0, 1), tbl.cell(0, 0))
        trpr = tbl.rows[0]._tr.get_or_add_trPr()
        h = OxmlElement("w:trHeight")
        h.set(qn("w:val"), "16000"), h.set(qn("w:hRule"), "atLeast")
        trpr.append(h)
        pad = Pt(20)
        for cell, c, wd in ((s_cell, C["side"], sw), (m_cell, C["main"], mw)):
            if c["bg"] and c["bg"].upper() != "#FFFFFF":
                cell_fill(cell, c["bg"])
            set_cell_margins(cell, Inches(0.55), pad, Inches(0.4), pad)
            widths[id(cell)] = wd - 2 * pad
        side_keys = [x for x in lay["sidebar_sections"] if x != "contact"]
        by_key = {s["key"]: s for s in sections}
        s_cell._tc.remove(s_cell.paragraphs[0]._p)
        m_cell._tc.remove(m_cell.paragraphs[0]._p)
        first = True
        if pdata and PH["where"] == "sidebar-top":
            inner = widths[id(s_cell)]
            add_photo(s_cell, inner if PH["size"] == "fill" else Pt(PH["size"]))
            first = False
        if "contact" in lay["sidebar_sections"] and model["contact_items"]:
            contact_block(s_cell, C["side"], 0)
            first = False
        for key in side_keys:
            if key in by_key:
                section(s_cell, by_key[key], C["side"], 0, first=first)
                first = False
        if first:
            s_cell.add_paragraph()
        header(m_cell, C["main"], 0)
        for s in sections:
            if s["key"] not in side_keys:
                section(m_cell, s, C["main"], 0)
        if not m_cell.paragraphs:
            m_cell.add_paragraph()
        tail = doc.add_paragraph()
        tail.paragraph_format.space_after = Pt(0)
        tail.add_run(" ").font.size = Pt(1)
    else:
        indent = M if bleed else 0
        if H_.get("band"):
            bc = C["band"]
            tbl = new_table(doc, 1, 1, [page_w])
            cell = tbl.cell(0, 0)
            cell_fill(cell, bc["bg"])
            set_cell_margins(cell, Pt(30), M, Pt(20), M)
            widths[id(cell)] = page_w - 2 * M
            cell._tc.remove(cell.paragraphs[0]._p)
            header(cell, bc, 0)
            spacer = doc.add_paragraph()
            spacer.paragraph_format.space_after = Pt(0)
            spacer.add_run(" ").font.size = Pt(4)
        elif pdata and PH["where"] in ("header-left", "header-right"):
            size, gap_ = Pt(PH["size"]), Pt(14)
            text_w = page_w - 2 * M - size - gap_
            left_photo = PH["where"] == "header-left"
            tbl = new_table(doc, 1, 2, [size + gap_, text_w] if left_photo else [text_w, size + gap_])
            p_cell, t_cell = (tbl.cell(0, 0), tbl.cell(0, 1)) if left_photo else (tbl.cell(0, 1), tbl.cell(0, 0))
            widths[id(t_cell)] = text_w
            for cell in (p_cell, t_cell):
                cell._tc.remove(cell.paragraphs[0]._p)
                set_cell_margins(cell, 0, 0, 0, 0)
            add_photo(p_cell, size, "left" if left_photo else "right")
            header(t_cell, C["single"], 0)
            doc.add_paragraph().paragraph_format.space_after = Pt(0)
        else:
            header(doc, C["single"], 0)
        widths[id(doc)] = page_w - 2 * M
        for s in sections:
            section(doc, s, C["single"], indent)

    doc.core_properties.title = f"{model['name']} Resume".strip()
    doc.core_properties.author = model["name"]
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
