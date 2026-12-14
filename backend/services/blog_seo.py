"""
Helpers for the blog (Step 4b): slugs, safe HTML, reading time, descriptions and schema.org JSON-LD.
Pure Python (no Flask, no database) so everything here is easy to test.
"""
import html
import re
import unicodedata
from html.parser import HTMLParser

# ----------------------------------------------------------------------------------------------
# slugs
# ----------------------------------------------------------------------------------------------
LEGACY_SLUG = re.compile(r'post-(\d+)')            # the old URL style: /blog/post-12
SLUG_OK = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')   # a-z, 0-9 and single hyphens


def slugify(text, maxlen=80):
    """'ATS Resume Format 2026: What Works?' -> 'ats-resume-format-2026-what-works'"""
    s = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode('ascii').lower()
    s = re.sub(r'[^a-z0-9]+', '-', s).strip('-')
    s = s[:maxlen].strip('-')
    if not s:
        return 'article'                              # e.g. a title written only in Hindi
    if LEGACY_SLUG.fullmatch(s):
        s = 'article-' + s                            # never collide with the legacy /post-<id> URLs
    return s


def valid_slug(slug):
    return bool(slug) and len(slug) <= 120 and bool(SLUG_OK.fullmatch(slug)) and not LEGACY_SLUG.fullmatch(slug)


# ----------------------------------------------------------------------------------------------
# text helpers
# ----------------------------------------------------------------------------------------------
class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self._skip = [], 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self._skip += 1
        elif tag in ('p', 'br', 'li', 'h1', 'h2', 'h3', 'h4', 'div'):
            self.parts.append(' ')
    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self._skip:
            self._skip -= 1
    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def plain_text(html_text):
    p = _Text()
    try:
        p.feed(str(html_text or ''))
        p.close()
    except Exception:
        pass
    return re.sub(r'\s+', ' ', ''.join(p.parts)).strip()


def truncate(text, limit=155):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit - 1].rsplit(' ', 1)[0].rstrip(' ,;:-')
    return cut + '\u2026'


def reading_time(html_text, wpm=200):
    words = len(plain_text(html_text).split())
    return max(1, round(words / wpm))


def _looks_like_slug(val):
    s = str(val or '').strip()
    return bool(s) and (' ' not in s) and s.count('-') >= 2


def seo_description(post):
    """meta_description if the editor wrote a real sentence, else the summary, else the first words of the article."""
    for key in ('meta_description', 'summary'):
        val = str(post.get(key) or '').strip()
        if val and not _looks_like_slug(val):
            return truncate(val, 160)
    return truncate(plain_text(post.get('content')), 155)


def seo_title(post, brand='ATS Resume Builder Pro'):
    custom = str(post.get('meta_title') or '').strip()
    if custom:
        return custom
    title = str(post.get('title') or '').strip()
    return title if len(title) + len(brand) + 3 > 70 else f"{title} | {brand}"


# ----------------------------------------------------------------------------------------------
# safe HTML for the article body (the editor writes raw HTML; this runs when the page is shown)
# ----------------------------------------------------------------------------------------------
ALLOWED_TAGS = {
    'p', 'br', 'hr', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'strong', 'b', 'em', 'i', 'u', 's', 'small', 'sup', 'sub', 'mark',
    'blockquote', 'code', 'pre', 'a', 'img', 'figure', 'figcaption', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'caption',
    'span', 'div', 'section', 'details', 'summary', 'iframe',
}
REMAP = {'h1': 'h2'}                                   # the page already has its own <h1>
DROP_WITH_CONTENT = {'script', 'style', 'noscript', 'template', 'object', 'embed', 'applet', 'svg', 'math', 'form', 'textarea', 'select', 'head', 'title'}
VOID = {'br', 'hr', 'img'}
GLOBAL_ATTRS = {'class', 'id', 'title', 'role', 'lang', 'dir', 'style'}
TAG_ATTRS = {
    'a': {'href', 'target', 'rel', 'name'}, 'img': {'src', 'alt', 'width', 'height', 'loading', 'decoding'},
    'td': {'colspan', 'rowspan'}, 'th': {'colspan', 'rowspan', 'scope'},
    'iframe': {'src', 'width', 'height', 'allowfullscreen', 'loading', 'title', 'frameborder'},
}
YOUTUBE = re.compile(r'https://(www\.youtube\.com|www\.youtube-nocookie\.com)/embed/[A-Za-z0-9_-]{6,20}(\?[A-Za-z0-9_=&%-]*)?')
DATA_IMG = re.compile(r'data:image/(png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=]+', re.I)
BAD_STYLE = re.compile(r'url\s*\(|expression|javascript:|@import|behavior|binding|<|>', re.I)


def _safe_url(value, tag, attr):
    v = re.sub(r'[\x00-\x20\x7f]+', '', html.unescape(str(value or '')))   # "java\tscript:" tricks
    if not v:
        return None
    low = v.lower()
    if tag == 'iframe':
        return v if YOUTUBE.fullmatch(v) else None
    if tag == 'img' and low.startswith('data:'):
        return v if DATA_IMG.fullmatch(v) else None
    if low.startswith('//'):
        return 'https:' + v                           # protocol-relative -> explicit https
    if low.startswith(('http://', 'https://', 'mailto:', 'tel:', '/', '#')):
        return v
    if re.match(r'^[a-z][a-z0-9+.-]*:', low):         # any other scheme (javascript:, vbscript:, data:text/html ...)
        return None
    return v                                           # plain relative link like "about" or "../x"


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.skip = [], [], 0
    # --- tags
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.skip:
            if tag in DROP_WITH_CONTENT:
                self.skip += 1
            return
        if tag in DROP_WITH_CONTENT:
            self.skip = 1
            return
        tag = REMAP.get(tag, tag)
        if tag not in ALLOWED_TAGS:
            return                                      # unknown tag: drop the tag, keep its text
        clean = []
        allowed = GLOBAL_ATTRS | TAG_ATTRS.get(tag, set())
        for name, value in attrs:
            name = (name or '').lower()
            if name not in allowed and not name.startswith('aria-'):
                continue
            value = '' if value is None else value
            if name in ('href', 'src'):
                value = _safe_url(value, tag, name)
                if value is None:
                    continue
            elif name == 'style':
                if BAD_STYLE.search(html.unescape(value)):
                    continue
            elif name == 'target' and value not in ('_blank', '_self'):
                continue
            clean.append((name, value))
        if tag == 'iframe' and not any(n == 'src' for n, _ in clean):
            return                                      # an iframe without an allowed source is useless: drop it
        if tag == 'a' and any(n == 'target' and v == '_blank' for n, v in clean):
            clean = [(n, v) for n, v in clean if n != 'rel'] + [('rel', 'noopener noreferrer')]
        attr_txt = ''.join(f' {n}="{html.escape(v, quote=True)}"' for n, v in clean)
        self.out.append(f'<{tag}{attr_txt}>')
        if tag not in VOID:
            self.stack.append(tag)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        tag = REMAP.get(tag.lower(), tag.lower())
        if tag not in VOID and self.stack and self.stack[-1] == tag and not self.skip:
            self.out.append(f'</{self.stack.pop()}>')
    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.skip:
            if tag in DROP_WITH_CONTENT:
                self.skip -= 1
            return
        tag = REMAP.get(tag, tag)
        if tag in VOID or tag not in ALLOWED_TAGS or tag not in self.stack:
            return
        while self.stack:                               # close anything left open inside
            top = self.stack.pop()
            self.out.append(f'</{top}>')
            if top == tag:
                break
    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))
    def handle_comment(self, data):
        pass
    def close_all(self):
        while self.stack:
            self.out.append(f'</{self.stack.pop()}>')


def sanitize_html(raw):
    """Keep formatting, headings, lists, links, images, tables and YouTube embeds; remove everything that can run code."""
    s = _Sanitizer()
    try:
        s.feed(str(raw or ''))
        s.close()
    except Exception:
        return html.escape(plain_text(raw))             # never fail open
    s.close_all()
    return ''.join(s.out)


# ----------------------------------------------------------------------------------------------
# schema.org
# ----------------------------------------------------------------------------------------------
def iso(dt):
    try:
        return dt.strftime('%Y-%m-%dT%H:%M:%S+05:30') if dt else None
    except Exception:
        return None


def build_jsonld(post, page_url, site_url, image_url, description, site_name='ATS Resume Builder Pro', logo_url=None):
    published, modified = iso(post.get('created_at')), iso(post.get('updated_at')) or iso(post.get('created_at'))
    raw_author = str(post.get('author') or '').strip()
    author_name = 'Mohammad Meraj' if (not raw_author or raw_author.lower() in ('meraj admin', 'admin', 'ats pro editorial')) else raw_author
    article = {
        '@context': 'https://schema.org', '@type': 'BlogPosting',
        'mainEntityOfPage': {'@type': 'WebPage', '@id': page_url},
        'headline': str(post.get('title') or '')[:110], 'description': description, 'image': [image_url],
        'author': {'@type': 'Person', 'name': author_name, 'url': f'{site_url}/about'},
        'publisher': {'@type': 'Organization', 'name': site_name,
                      'logo': {'@type': 'ImageObject', 'url': logo_url or f'{site_url}/static/images/favicon.png'}},
    }
    if published:
        article['datePublished'] = published
        article['dateModified'] = modified
    if post.get('category'):
        article['articleSection'] = post['category']
    crumbs = {
        '@context': 'https://schema.org', '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': f'{site_url}/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Blog', 'item': f'{site_url}/blog'},
            {'@type': 'ListItem', 'position': 3, 'name': str(post.get('title') or '')[:110], 'item': page_url},
        ],
    }
    return [article, crumbs]
