"""Cover letter as a text-based PDF. Layout, colors and header come from the cover template spec."""
import html
from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (BaseDocTemplate, Frame, FrameBreak, HRFlowable, ListFlowable, ListItem,
                                NextPageTemplate, PageTemplate, Paragraph, Spacer, Table, TableStyle)

from backend.pdf.fonts import register_pdf_font
from backend.pdf.pdf_config import LEADING, SIZE_SCALE
from backend.pdf.pdf_renderer import _AL, _esc, _markup, _safe
from backend.pdf.style import tok
from backend.services.cover_letter_service import build_model
from backend.services.cover_template_service import get_spec
from backend.utils.rich_text import parse_blocks


def render_cover_pdf(r):
    d = r["design"]
    spec = get_spec(d["template"])
    fam = dict(zip(("r", "b", "i", "bi"), register_pdf_font(d["font"])))
    k, lead = SIZE_SCALE[d["size"]], LEADING[d["spacing"]]
    model = build_model(r)
    H_, B = spec["header"], spec["body"]
    accent, ink, muted, gap = d["accent"], B["ink"], B["muted"], spec["gap"]
    body = B["size"] * k
    W, H = A4
    stripe = spec.get("stripe")
    stripe_w = stripe["width"] if stripe else 0
    left_m = (0.9 * inch) + (stripe_w * 1.2 if stripe else 0)
    right_m, top, bottom = 0.9 * inch, 0.75 * inch, 0.7 * inch
    cw = W - left_m - right_m
    page_bg = tok(spec["page_bg"], ink, muted, accent)

    def style(name, font="r", size=body, color=ink, align=TA_LEFT, before=0, after=0, **kw):
        return ParagraphStyle(name, fontName=fam[font], fontSize=size, leading=size * lead, textColor=HexColor(color),
                              alignment=align, spaceBefore=before, spaceAfter=after, **kw)

    def header(c_ink, c_muted, w):
        al = {"center": TA_CENTER, "left": TA_LEFT}[H_["align"]]
        left, right = [], []
        if model["name"]:
            name = model["name"].upper() if H_["name_case"] == "upper" else model["name"]
            left.append(Paragraph(_esc(name), style("name", "b" if H_["name_weight"] == "bold" else "r", H_["name_size"] * k,
                                                   tok(H_["name_color"], c_ink, c_muted, accent), al, after=2)))
        if model["title"]:
            t = model["title"].upper() if H_["title_case"] == "upper" else model["title"]
            left.append(Paragraph(_esc(t), style("title", "r", body * 1.05, tok(H_["title_color"], c_ink, c_muted, accent), al, after=2)))
        mode = H_["contact"]
        small = body * 0.95
        if mode == "line" and model["contact"]:
            left.append(Paragraph(_esc("  |  ".join(model["contact"])), style("contact", size=small, color=c_muted, align=al)))
        elif mode == "stack":
            for label, value in model["contact_items"]:
                left.append(Paragraph(f"<b>{_esc(label)}:</b> {_esc(value)}", style("contact", size=small, color=c_muted, align=al)))
        elif mode == "split":
            for _, value in model["contact_items"]:
                right.append(Paragraph(_esc(value), style("contact", size=small, color=c_muted, align=TA_RIGHT)))
        out = left
        if right:
            t = Table([[left, right]], colWidths=[w * 0.56, w * 0.44])
            t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                   ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            out = [t]
        if H_.get("rule"):
            rc = tok(H_["rule"]["color"], c_ink, c_muted, accent)
            out += [Spacer(1, 6), HRFlowable(width="100%", thickness=H_["rule"]["width"], color=HexColor(rc), spaceBefore=0, spaceAfter=2)]
        return out

    def rich(html_value):
        flow, blocks, i = [], parse_blocks(html_value), 0
        while i < len(blocks):
            b = blocks[i]
            if b["list"]:
                kind, items = b["list"], []
                while i < len(blocks) and blocks[i]["list"] == kind:
                    items.append(ListItem(Paragraph(_markup(blocks[i]["runs"]), style("li", align=_AL[blocks[i]["align"]])), leftIndent=14))
                    i += 1
                flow.append(ListFlowable(items, bulletType="bullet" if kind == "ul" else "1", start="\u2022" if kind == "ul" else None,
                                         leftIndent=14, bulletFontName=fam["r"], bulletFontSize=body, bulletColor=HexColor(ink),
                                         bulletFormat="%s." if kind == "ol" else None))
                flow.append(Spacer(1, body * 0.6))
            else:
                flow.append(Paragraph(_markup(b["runs"]), style("p", align=_AL[b["align"]], after=body * 0.85)))
                i += 1
        return flow

    flows = []
    if model["date"]:
        flows.append(Paragraph(_esc(model["date"]), style("date", color=muted, align=TA_RIGHT if spec["date_align"] == "right" else TA_LEFT, after=gap)))
    for idx, line in enumerate(model["to_lines"]):
        flows.append(Paragraph(f"<b>{_esc(line)}</b>" if idx == 0 else _esc(line), style("to")))
    if model["to_lines"]:
        flows.append(Spacer(1, gap))
    if model["subject"]:
        col = accent if spec["subject"]["style"] == "accent" else ink
        flows.append(Paragraph(f"<b>{_esc(model['subject'])}</b>", style("subject", "r", color=col, after=gap * 0.8)))
    flows.append(Paragraph(_esc(model["salutation"]), style("sal", after=gap * 0.7)))
    flows += rich(model["body"])
    flows.append(Paragraph(_esc(model["closing"]), style("close", before=gap * 0.3, after=gap * 2)))
    if model["signature"]:
        flows.append(Paragraph(f"<b>{_esc(model['signature'])}</b>", style("sign")))

    def draw_bg(canv, doc):
        canv.saveState()
        if page_bg:
            canv.setFillColor(HexColor(page_bg))
            canv.rect(0, 0, W, H, stroke=0, fill=1)
        if stripe:
            canv.setFillColor(HexColor(tok(stripe["color"], ink, muted, accent)))
            canv.rect(0, 0, stripe_w, H, stroke=0, fill=1)
        canv.restoreState()

    later = Frame(left_m, bottom, cw, H - top - bottom, 0, 0, 0, 0, id="later")
    if H_.get("band"):
        b_ink = tok(H_["band_ink"], ink, muted, accent)
        cell = header(b_ink, b_ink, W - left_m - right_m)
        tbl = Table([[cell]], colWidths=[W])
        tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), HexColor(tok(H_["band"], ink, muted, accent))),
                                 ("LEFTPADDING", (0, 0), (-1, -1), left_m), ("RIGHTPADDING", (0, 0), (-1, -1), right_m),
                                 ("TOPPADDING", (0, 0), (-1, -1), 30), ("BOTTOMPADDING", (0, 0), (-1, -1), 22)]))
        bh = tbl.wrap(W, H)[1]
        first = [Frame(0, H - bh, W, bh, 0, 0, 0, 0, id="band"), Frame(left_m, bottom, cw, H - bh - bottom - 24, 0, 0, 0, 0, id="body")]
        story = [NextPageTemplate("later"), tbl, FrameBreak(), Spacer(1, 6)] + flows
    else:
        first = [Frame(left_m, bottom, cw, H - top - bottom, 0, 0, 0, 0, id="first")]
        story = [NextPageTemplate("later")] + header(ink, muted, cw) + [Spacer(1, gap * 1.6)] + flows

    buf = BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, title=_safe(f"{model['name']} Cover Letter".strip()), author=_safe(model["name"]))
    doc.addPageTemplates([PageTemplate("first", first, onPage=draw_bg), PageTemplate("later", [later], onPage=draw_bg)])
    doc.build(story)
    return buf.getvalue()
