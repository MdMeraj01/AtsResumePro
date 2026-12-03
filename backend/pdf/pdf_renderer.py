"""Text-based PDF (no images, no photo) so applicant tracking systems can read every word.
Layout, colors and headings come from the template spec."""
import html
from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, FrameBreak, HRFlowable, KeepInFrame, KeepTogether,
                                ListFlowable, ListItem, NextPageTemplate, PageTemplate, Paragraph, Spacer, Table, TableStyle)

from backend.pdf.fonts import register_pdf_font
from backend.pdf.pdf_config import LEADING, SIZE_SCALE
from backend.pdf.style import resolve, tok
from backend.services.resume_service import build_model
from backend.services.template_service import get_spec
from backend.utils.images import photo_bytes
from backend.utils.rich_text import parse_blocks

_AL = {"left": TA_LEFT, "center": TA_CENTER, "right": TA_RIGHT, "justify": TA_JUSTIFY}


def _safe(text):
    """Embedded fonts cover most Latin text. Anything a font cannot show would become a box, so replace it."""
    return (text or "").encode("cp1252", "replace").decode("cp1252")


def _esc(text):
    return html.escape(_safe(text), quote=False)


def _markup(runs):
    out = []
    for text, b, i, u in runs:
        s = _esc(text)
        if u:
            s = f"<u>{s}</u>"
        if i:
            s = f"<i>{s}</i>"
        if b:
            s = f"<b>{s}</b>"
        out.append(s)
    return "".join(out)


class Photo(Flowable):
    """A square picture, optionally clipped to a circle. It is an image in the PDF; all other content stays text."""

    def __init__(self, reader, size, circle, hAlign="LEFT"):
        super().__init__()
        self.reader, self.size, self.circle, self.hAlign = reader, size, circle, hAlign
        self.width = self.height = size

    def wrap(self, avail_w, avail_h):
        return self.size, self.size

    def draw(self):
        c = self.canv
        c.saveState()
        if self.circle:
            path = c.beginPath()
            path.circle(self.size / 2, self.size / 2, self.size / 2)
            c.clipPath(path, stroke=0, fill=0)
        c.drawImage(self.reader, 0, 0, self.size, self.size)
        c.restoreState()


def render_pdf(r):
    d = r["design"]
    spec = get_spec(d["template"])
    fam = dict(zip(("r", "b", "i", "bi"), register_pdf_font(d["font"])))
    k, lead = SIZE_SCALE[d["size"]], LEADING[d["spacing"]]
    C = resolve(spec, d["accent"])
    model = build_model(r)
    H_, SEC, ENT, SK = spec["header"], spec["section"], spec["entry"], spec["skills"]
    body = spec["body"]["size"] * k
    gap = spec["gap"]
    W, H = A4
    M = 0.6 * inch
    PH = spec.get("photo")
    pdata = photo_bytes(model["photo"]) if (PH and model.get("photo")) else b""

    def photo_flow(size, align="LEFT"):
        return Photo(ImageReader(BytesIO(pdata)), size, PH["shape"] == "circle", align)
    side = spec["layout"]["type"] == "sidebar"
    left_side = spec["layout"]["side"] == "left"

    def style(name, font="r", size=body, color="#111111", align=TA_LEFT, before=0, after=0, **kw):
        return ParagraphStyle(name, fontName=fam[font], fontSize=size, leading=size * lead, textColor=HexColor(color),
                              alignment=align, spaceBefore=before, spaceAfter=after, **kw)

    def esc_t(text, case):
        text = text.upper() if case == "upper" else text
        return _esc(text)

    # ---------- rich text ----------
    def rich(html_value, c, w):
        flow, blocks, i = [], parse_blocks(html_value), 0
        while i < len(blocks):
            b = blocks[i]
            if b["list"]:
                kind, items = b["list"], []
                while i < len(blocks) and blocks[i]["list"] == kind:
                    items.append(ListItem(Paragraph(_markup(blocks[i]["runs"]), style("li", color=c["ink"], align=_AL[blocks[i]["align"]])),
                                          leftIndent=13))
                    i += 1
                flow.append(ListFlowable(items, bulletType="bullet" if kind == "ul" else "1",
                                         start="\u2022" if kind == "ul" else None, leftIndent=13, bulletFontName=fam["r"],
                                         bulletFontSize=body, bulletColor=HexColor(c["ink"]),
                                         bulletFormat="%s." if kind == "ol" else None))
            else:
                flow.append(Paragraph(_markup(b["runs"]), style("p", color=c["ink"], align=_AL[b["align"]], after=1)))
                i += 1
        return flow

    # ---------- headings ----------
    def heading(sec, c, w, first=False):
        title = SEC["titles"].get(sec["key"], sec["title"])
        size, st, before = SEC["size"] * k, SEC["style"], 0 if first else gap
        text = esc_t(title, SEC["case"])
        rw = SEC["rule_width"]
        if st == "bar":
            tag = f"<i>{text}</i>" if SEC["bar_italic"] else text
            t = Table([[Paragraph(f"<b>{tag}</b>", style("h", "b", size, c["head"]))]], colWidths=[w])
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), HexColor(SEC["bar_bg"])),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                   ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            t.keepWithNext = 1
            return [Spacer(1, before), t, Spacer(1, 4)]
        p = Paragraph(f"<b>{text}</b>", style("h", "b", size, c["head"], before=before, after=1 if st != "plain" else 4, keepWithNext=1))
        if st == "plain":
            return [p]
        line = HRFlowable(width="100%" if st == "rule" else 28, thickness=rw, color=HexColor(c["rule"]), spaceBefore=1,
                          spaceAfter=4 if st == "rule" else 5, hAlign="LEFT")
        line.keepWithNext = 1
        return [p, line]

    # ---------- entries, skills, contact ----------
    def entry(it, c, w, keep=True):
        head_col = tok(ENT["head_color"], c["ink"], c["muted"], c["accent"])
        sub_col = tok(ENT["sub_color"], c["ink"], c["muted"], c["accent"])
        head = Paragraph(f"<b>{_esc(it['head'])}</b>", style("eh", "r", color=head_col))
        group = []
        if ENT["dates"] == "right" and it["right"]:
            row = Table([[head, Paragraph(_esc(it["right"]), style("er", color=c["muted"], align=TA_RIGHT))]],
                        colWidths=[w * 0.66, w * 0.34])
            row.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                     ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                                     ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            group.append(row)
        else:
            group.append(head)
            if it["right"]:
                group.append(Paragraph(_esc(it["right"]), style("er", "i", color=c["muted"])))
        if it["sub"]:
            group.append(Paragraph(_esc(it["sub"]), style("sub", "i" if ENT["sub_italic"] else "r", color=sub_col)))
        if it.get("meta"):
            group.append(Paragraph(_esc(it["meta"]), style("meta", color=c["muted"])))
        first = rich(it["html"], c, w)
        head_block = [KeepTogether(group + first[:1])] if keep else group + first[:1]
        return head_block + first[1:] + [Spacer(1, 4)]

    def skills(it, c, w):
        if SK["style"] != "columns":
            label = f"<b>{_esc(it['label'])}:</b> " if it["label"] else ""
            return [Paragraph(label + _esc(it["text"]), style("line", color=c["ink"], after=1))]
        flow = []
        if it["label"]:
            flow.append(Paragraph(f"<b>{_esc(it['label'])}</b>", style("sl", color=c["ink"], after=2)))
        words = [x.strip() for x in it["text"].split(",") if x.strip()]
        n = max(1, int(SK["columns"]))
        rows = [words[i:i + n] + [""] * (n - len(words[i:i + n])) for i in range(0, len(words), n)]
        chip = SK.get("chip_bg")
        cell = style("chip", color=c["ink"], align=TA_CENTER if chip else TA_LEFT, size=body * 0.95)
        t = Table([[Paragraph(_esc(x), cell) if x else "" for x in row] for row in rows], colWidths=[w / n] * n)
        ts = [("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
              ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        if chip:
            gapc = HexColor(c.get("bg") or "#FFFFFF")
            for ri, row in enumerate(rows):
                for ci, x in enumerate(row):
                    if x:
                        ts.append(("BACKGROUND", (ci, ri), (ci, ri), HexColor(chip)))
            ts.append(("INNERGRID", (0, 0), (-1, -1), 3, gapc))
            ts.append(("BOX", (0, 0), (-1, -1), 0, gapc))
        else:
            ts[0:0] = [("LEFTPADDING", (0, 0), (0, -1), 0)]
        t.setStyle(TableStyle(ts))
        return flow + [t, Spacer(1, 3)]

    def section(sec, c, w, first=False, keep=True):
        out = heading(sec, c, w, first)
        for it in sec["items"]:
            if it["kind"] == "rich":
                out += rich(it["html"], c, w)
            elif it["kind"] == "line":
                out += skills(it, c, w) if sec["key"] == "skills" else \
                    [Paragraph((f"<b>{_esc(it['label'])}:</b> " if it["label"] else "") + _esc(it["text"]), style("line", color=c["ink"], after=1))]
            else:
                out += entry(it, c, w, keep)
        return out

    def contact_block(c, w, first=True):
        if not model["contact_items"]:
            return []
        out = heading({"key": "contact", "title": "Contact"}, c, w, first)
        for label, value in model["contact_items"]:
            out.append(Paragraph(f"<b>{_esc(label)}</b>", style("cl", color=c["ink"], size=body * 0.92)))
            out.append(Paragraph(_esc(value), style("cv", color=c["ink"], after=4)))
        return out

    # ---------- header ----------
    def header(c, w):
        al = TA_CENTER if H_["align"] == "center" else TA_LEFT
        out = []
        if model["name"]:
            name = model["name"].upper() if H_["name_case"] == "upper" else model["name"]
            out.append(Paragraph(_esc(name), style("name", "b" if H_["name_weight"] == "bold" else "r", H_["name_size"] * k,
                                                  tok(H_["name_color"], c["ink"], c["muted"], c["accent"]), al, after=2)))
        if model["title"]:
            t = model["title"].upper() if H_["title_case"] == "upper" else model["title"]
            out.append(Paragraph(_esc(t), style("title", "i" if H_["title_italic"] else "r", body * 1.1,
                                               tok(H_["title_color"], c["ink"], c["muted"], c["accent"]), al, after=2)))
        mode = H_["contact"]
        col = c["muted"]
        if mode == "line" and model["contact"]:
            out.append(Paragraph(_esc("  |  ".join(model["contact"])), style("contact", size=body * 0.95, color=col, align=al)))
        elif mode == "stack":
            for label, value in model["contact_items"]:
                out.append(Paragraph(f"<b>{_esc(label)}:</b> {_esc(value)}", style("contact", size=body * 0.95, color=col, align=al)))
        elif mode == "row" and model["contact_items"]:
            acc = c["accent"]
            parts = "     ".join(f'<font color="{acc}"><b>{_esc(a)}:</b></font> {_esc(b)}' for a, b in model["contact_items"])
            out.append(Paragraph(parts, style("contact", size=body * 0.95, color=col, align=al)))
        if H_.get("rule"):
            rc = tok(H_["rule"]["color"], c["ink"], c["muted"], c["accent"])
            out.append(Spacer(1, 4))
            out.append(HRFlowable(width="100%", thickness=H_["rule"]["width"], color=HexColor(rc), spaceBefore=0, spaceAfter=2))
        return out

    # ---------- page frames ----------
    top, bottom = 0.55 * inch, 0.55 * inch
    sections = model["sections"]

    def draw_bg(canv, doc):
        canv.saveState()
        if C["page_bg"]:
            canv.setFillColor(HexColor(C["page_bg"]))
            canv.rect(0, 0, W, H, stroke=0, fill=1)
        if side:
            sw = spec["layout"]["width"] * W
            sx = 0 if left_side else W - sw
            for bg, x, wid in ((C["side"]["bg"], sx, sw), (C["main"]["bg"], sw if left_side else 0, W - sw)):
                if bg and bg.upper() != "#FFFFFF":
                    canv.setFillColor(HexColor(bg))
                    canv.rect(x, 0, wid, H, stroke=0, fill=1)
        canv.restoreState()

    story, templates = [], []
    if side:
        sw = spec["layout"]["width"] * W
        mw = W - sw
        side_x, main_x = (0, sw) if left_side else (mw, 0)
        sp, mp = 20, 24
        side_keys = [kx for kx in spec["layout"]["sidebar_sections"] if kx != "contact"]
        by_key = {s["key"]: s for s in sections}
        side_flow = []
        if pdata and PH["where"] == "sidebar-top":
            size = sw - 2 * sp if PH["size"] == "fill" else PH["size"]
            side_flow += [photo_flow(size), Spacer(1, 12)]
        if "contact" in spec["layout"]["sidebar_sections"]:
            side_flow += contact_block(C["side"], sw - 2 * sp)
        for kx in side_keys:
            if kx in by_key:
                side_flow += section(by_key[kx], C["side"], sw - 2 * sp, first=not side_flow, keep=False)
        main_flow = header(C["main"], mw - 2 * mp)
        first_main = not main_flow
        for s in sections:
            if s["key"] not in side_keys:
                main_flow += section(s, C["main"], mw - 2 * mp, first=False)
        sf = Frame(side_x, 0, sw, H, sp, top, sp, bottom, id="side", showBoundary=0)
        mf = Frame(main_x, 0, mw, H, mp, top, mp, bottom, id="main", showBoundary=0)
        templates = [PageTemplate("first", [sf, mf] if left_side else [mf, sf], onPage=draw_bg),
                     PageTemplate("later", [Frame(main_x, 0, mw, H, mp, top, mp, bottom, id="main2")], onPage=draw_bg)]
        side_kif = KeepInFrame(sw - 2 * sp, H - top - bottom, side_flow or [Spacer(1, 1)], mode="shrink")
        story = [NextPageTemplate("later")]
        story += [side_kif, FrameBreak()] if left_side else [FrameBreak(), side_kif]
        # in a right-hand sidebar the main frame is first, so main content must come first
        if not left_side:
            story = [NextPageTemplate("later")] + main_flow + [FrameBreak(), side_kif]
            main_flow = []
        story += main_flow if left_side else []
        if not left_side:
            pass
    else:
        cw = W - 2 * M
        later = Frame(M, bottom, cw, H - top - bottom, 0, 0, 0, 0, id="later")
        main = []
        if H_.get("band"):
            bc = C["band"]
            cell = header(bc, cw)
            tbl = Table([[cell]], colWidths=[W])
            tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), HexColor(bc["bg"])),
                                     ("LEFTPADDING", (0, 0), (-1, -1), M), ("RIGHTPADDING", (0, 0), (-1, -1), M),
                                     ("TOPPADDING", (0, 0), (-1, -1), 30), ("BOTTOMPADDING", (0, 0), (-1, -1), 20)]))
            bh = tbl.wrap(W, H)[1]
            first = [Frame(0, H - bh, W, bh, 0, 0, 0, 0, id="band"),
                     Frame(M, bottom, cw, H - bh - bottom - 6, 0, 0, 0, 0, id="body")]
            story = [NextPageTemplate("later"), tbl, FrameBreak()]
            templates = [PageTemplate("first", first, onPage=draw_bg), PageTemplate("later", [later], onPage=draw_bg)]
        else:
            first = Frame(M, bottom, cw, H - top - bottom, 0, 0, 0, 0, id="first")
            hd = header(C["single"], cw)
            if pdata and PH["where"] in ("header-left", "header-right"):
                size, gap_ = PH["size"], 14
                left_photo = PH["where"] == "header-left"
                cells = [photo_flow(size), hd] if left_photo else [hd, photo_flow(size, "RIGHT")]
                widths_ = [size + gap_, cw - size - gap_] if left_photo else [cw - size - gap_, size + gap_]
                ht = Table([cells], colWidths=widths_)
                ht.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                                        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (-1, 0), (-1, 0), "LEFT" if left_photo else "RIGHT"),
                                        ("RIGHTPADDING", (0, 0), (0, 0), gap_ if left_photo else 0)]))
                hd = [ht]
            story = [NextPageTemplate("later")] + hd
            templates = [PageTemplate("first", [first], onPage=draw_bg), PageTemplate("later", [later], onPage=draw_bg)]
        for idx, s in enumerate(sections):
            story += section(s, C["single"], cw, first=False)

    buf = BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, title=_safe(f"{model['name']} Resume".strip()), author=_safe(model["name"]))
    doc.addPageTemplates(templates)
    doc.build(story or [Paragraph("Empty resume", style("empty"))])
    return buf.getvalue()
