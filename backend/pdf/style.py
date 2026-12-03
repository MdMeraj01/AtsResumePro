"""Turns a template spec + the chosen accent into concrete colors for each part of the page.
backend/static/js/resume-preview.js applies the same rules for the browser preview."""

WHITE = "#FFFFFF"


def tok(token, ink, muted, accent):
    if not token:
        return None
    if token == "ink":
        return ink
    if token == "muted":
        return muted
    if token == "accent":
        return accent
    if token == "white":
        return WHITE
    return token


def resolve(spec, accent):
    """Colors for: single (whole page), main, side and band (header band) containers."""
    body, lay, sec = spec["body"], spec["layout"], spec["section"]
    ink0, muted0 = body["ink"], body["muted"]
    page_bg = tok(spec.get("page_bg"), ink0, muted0, accent)
    out = {"page_bg": page_bg, "accent": accent}

    def ctx(bg, ink, muted, dark):
        # on a dark or accent-colored background headings and rules use the text color
        head = ink if dark else tok(sec["color"], ink, muted, accent)
        rule = ink if dark else tok(sec["rule_color"], ink, muted, accent)
        return {"bg": bg, "ink": ink, "muted": muted, "head": head, "rule": rule, "accent": accent, "dark": dark}

    if lay["type"] == "sidebar":
        s_bg = tok(lay["sidebar_bg"], ink0, muted0, accent)
        s_ink = tok(lay["sidebar_ink"], ink0, muted0, accent)
        s_dark = lay["sidebar_ink"] == "white"
        out["side"] = ctx(s_bg, s_ink, s_ink, s_dark)
        m_bg = tok(lay.get("main_bg"), ink0, muted0, accent)
        m_ink = tok(lay["main_ink"], ink0, muted0, accent)
        m_dark = lay["main_ink"] == "white"
        out["main"] = ctx(m_bg, m_ink, m_ink if m_dark else muted0, m_dark)
    out["single"] = ctx(page_bg, ink0, muted0, False)
    band = spec["header"].get("band")
    if band:
        b_ink = tok(spec["header"]["band_ink"], ink0, muted0, accent)
        out["band"] = {"bg": tok(band, ink0, muted0, accent), "ink": b_ink, "muted": b_ink, "head": b_ink, "rule": b_ink,
                       "accent": accent, "dark": True}
    return out
