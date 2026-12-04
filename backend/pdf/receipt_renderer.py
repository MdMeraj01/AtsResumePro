"""Payment receipt as a compact text-based PDF (Carlito/Calibri font with rupee glyph)."""
import html
from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.pdf.fonts import register_pdf_font

BRAND_PRIMARY = HexColor("#0F766E")
INK = HexColor("#171717")
MUTED = HexColor("#626262")
LINE = HexColor("#E5E7EB")


def render_receipt(d: dict) -> bytes:
    """Render an A4 payment receipt PDF and return raw bytes."""
    fam = dict(zip(("r", "b", "i", "bi"), register_pdf_font("calibri")))
    glyphs = pdfmetrics.getFont(fam["r"]).face.charToGlyph
    w = A4[0] - 2 * 0.8 * inch - 12

    def _safe(text):
        return "".join(ch if (ord(ch) in glyphs or ch == " ") else "?" for ch in str(text or ""))

    def _esc(text):
        return html.escape(_safe(text), quote=False)

    def st(name, font="r", size=10.5, color=INK, align=0, before=0, after=0):
        return ParagraphStyle(
            name,
            fontName=fam[font],
            fontSize=size,
            leading=size * 1.4,
            textColor=color,
            alignment=align,
            spaceBefore=before,
            spaceAfter=after,
        )

    biz = d["business"]
    left = [Paragraph(_esc(biz["name"]), st("biz", "b", 20, BRAND_PRIMARY))]
    for line in (biz.get("address") or "").splitlines():
        if line.strip():
            left.append(Paragraph(_esc(line.strip()), st("addr", color=MUTED)))
    if biz.get("gstin"):
        left.append(Paragraph(f"GSTIN: {_esc(biz['gstin'])}", st("gst", color=MUTED)))

    right = [
        Paragraph("PAYMENT RECEIPT", st("rt", "b", 13, BRAND_PRIMARY, TA_RIGHT)),
        Paragraph(f"Receipt no. <b>{_esc(d['number'])}</b>", st("rn", align=TA_RIGHT)),
        Paragraph(f"Date: {_esc(d['paid_on'])}", st("rd", color=MUTED, align=TA_RIGHT)),
    ]
    head = Table([[left, right]], colWidths=[w * 0.55, w * 0.45])
    head.setStyle(
        TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ])
    )

    story = [
        head,
        Spacer(1, 14),
        HRFlowable(width="100%", thickness=0.75, color=LINE),
        Spacer(1, 14),
        Paragraph("BILLED TO", st("bt", "b", 9, MUTED)),
        Paragraph(_esc(d["buyer"]["name"]), st("bn", "b", 12)),
        Paragraph(_esc(d["buyer"]["email"]), st("be", color=MUTED)),
        Spacer(1, 18),
    ]

    item = [Paragraph(f"<b>{_esc(d['title'])}</b>", st("it"))]
    for line in d.get("lines") or []:
        item.append(Paragraph(f"\u2022 {_esc(line)}", st("il", size=9.5, color=MUTED)))
    if d.get("valid_until"):
        item.append(Paragraph(f"\u2022 Valid until {_esc(d['valid_until'])}", st("iv", size=9.5, color=MUTED)))

    table = Table(
        [
            [Paragraph("DESCRIPTION", st("th", "b", 9, MUTED)), Paragraph("AMOUNT", st("th2", "b", 9, MUTED, TA_RIGHT))],
            [item, Paragraph(_esc(d["amount_text"]), st("am", align=TA_RIGHT))],
            [
                Paragraph("<b>Total paid</b>", st("tt", size=12)),
                Paragraph(f"<b>{_esc(d['amount_text'])}</b>", st("tv", size=12, align=TA_RIGHT)),
            ],
        ],
        colWidths=[w * 0.75, w * 0.25],
    )
    table.setStyle(
        TableStyle([
            ("LINEBELOW", (0, 0), (-1, 1), 0.5, LINE),
            ("LINEABOVE", (0, 2), (-1, 2), 1, BRAND_PRIMARY),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ])
    )

    story += [table, Spacer(1, 22), Paragraph("PAYMENT DETAILS", st("pd", "b", 9, MUTED)), Spacer(1, 4)]
    rows = [("Status", "Paid"), ("Order number", f"#{d['order_id']}"), ("Paid via", d["provider_label"])]
    if d.get("payment_id"):
        rows.append(("Payment reference", d["payment_id"]))
    det = Table(
        [[Paragraph(_esc(a), st("dk", color=MUTED)), Paragraph(_esc(b), st("dv"))] for a, b in rows],
        colWidths=[w * 0.3, w * 0.7],
    )
    det.setStyle(
        TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ])
    )
    support_txt = f" Questions? Write to {_esc(biz['support'])}." if biz.get("support") else ""
    story += [
        det,
        Spacer(1, 30),
        HRFlowable(width="100%", thickness=0.75, color=LINE),
        Spacer(1, 8),
        Paragraph("Thank you for your purchase." + support_txt, st("ft", size=9.5, color=MUTED)),
    ]

    buf = BytesIO()
    SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=0.8 * inch,
        rightMargin=0.8 * inch,
        topMargin=0.8 * inch,
        bottomMargin=0.8 * inch,
        title=_safe(f"Receipt {d['number']}"),
        author=_safe(biz["name"]),
    ).build(story)
    return buf.getvalue()
