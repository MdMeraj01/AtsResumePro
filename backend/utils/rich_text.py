"""Safe handling of the small HTML the resume editor produces (b, i, u, lists, alignment)."""
import html
import re
from html.parser import HTMLParser

ALIGNS = {"left", "center", "right", "justify"}
MAX_LEN = 8000


def _align(attrs):
    a = dict(attrs)
    v = (a.get("align") or "").lower()
    if not v:
        m = re.search(r"text-align\s*:\s*(left|center|right|justify)", (a.get("style") or "").lower())
        v = m.group(1) if m else ""
    return v if v in ALIGNS else None


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.cur = [], None
        self.b = self.i = self.u = 0
        self.lists, self.align = [], [None]
        self.props = {"list": None, "align": "left"}

    def _default(self):
        return {"list": self.lists[-1] if self.lists else None, "align": self.align[-1] or "left"}

    def _flush(self):
        if self.cur:
            runs = self.cur["runs"]
            if runs and any(t.strip() for t, *_ in runs):
                runs[0] = (runs[0][0].lstrip(),) + runs[0][1:]
                runs[-1] = (runs[-1][0].rstrip(),) + runs[-1][1:]
                self.blocks.append(self.cur)
        self.cur = None

    def handle_starttag(self, tag, attrs):
        al = _align(attrs)
        if tag in ("ul", "ol"):
            self._flush()
            self.lists.append(tag)
            self.align.append(al or self.align[-1])
            self.props = self._default()
        elif tag == "li":
            self._flush()
            self.props = {"list": self.lists[-1] if self.lists else "ul", "align": al or self.align[-1] or "left"}
        elif tag in ("p", "div"):
            self._flush()
            self.props = {"list": self.lists[-1] if self.lists else None, "align": al or self.align[-1] or "left"}
        elif tag == "br":
            self._flush()
        elif tag in ("b", "strong"):
            self.b += 1
        elif tag in ("i", "em"):
            self.i += 1
        elif tag == "u":
            self.u += 1

    def handle_endtag(self, tag):
        if tag in ("li", "p", "div"):
            self._flush()
            self.props = self._default()
        elif tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()
            if len(self.align) > 1:
                self.align.pop()
            self.props = self._default()
        elif tag in ("b", "strong"):
            self.b = max(0, self.b - 1)
        elif tag in ("i", "em"):
            self.i = max(0, self.i - 1)
        elif tag == "u":
            self.u = max(0, self.u - 1)

    def handle_data(self, data):
        data = re.sub(r"\s+", " ", data)
        if not data:
            return
        if self.cur is None:
            self.cur = {**self.props, "runs": []}
        self.cur["runs"].append((data, self.b > 0, self.i > 0, self.u > 0))


def parse_blocks(value):
    """HTML string -> [{"list": None|"ul"|"ol", "align": str, "runs": [(text, bold, italic, underline)]}]"""
    p = _Parser()
    p.feed(str(value or "")[:MAX_LEN])
    p.close()
    p._flush()
    return p.blocks


def _runs_html(runs):
    out = []
    for text, b, i, u in runs:
        s = html.escape(text, quote=False)
        if u:
            s = f"<u>{s}</u>"
        if i:
            s = f"<i>{s}</i>"
        if b:
            s = f"<b>{s}</b>"
        out.append(s)
    return "".join(out)


def blocks_to_html(blocks):
    out, i = [], 0
    while i < len(blocks):
        b = blocks[i]
        if b["list"]:
            tag, items = b["list"], []
            while i < len(blocks) and blocks[i]["list"] == tag:
                x = blocks[i]
                al = f' align="{x["align"]}"' if x["align"] != "left" else ""
                items.append(f"<li{al}>{_runs_html(x['runs'])}</li>")
                i += 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
        else:
            al = f' align="{b["align"]}"' if b["align"] != "left" else ""
            out.append(f"<p{al}>{_runs_html(b['runs'])}</p>")
            i += 1
    return "".join(out)


def sanitize_html(value):
    return blocks_to_html(parse_blocks(value))


def to_plain(value):
    return "\n".join("".join(r[0] for r in b["runs"]) for b in parse_blocks(value))
