"""Lightweight in-process CSS/JS minifier and gzip response cache."""
import gzip
import os
import threading

_MIN_CACHE = {}
_GZ_CACHE = {}
_LOCK = threading.Lock()

# Tokens after which `/` starts a regex literal in JS rather than division
_REGEX_PREV_KEYWORDS = {
    'return', 'throw', 'case', 'delete', 'void', 'typeof', 'in',
    'instanceof', 'new', 'else', 'do', 'yield', 'await', 'of',
}
_REGEX_PREV_CHARS = set('(=:[!&|?,;{}~^+-*%<>')


def minify_css(src: str) -> str:
    """Strip CSS comments and collapsible whitespace while keeping strings and url() safe."""
    out = []
    i = 0
    n = len(src)
    in_str = None
    in_calc = 0
    space_pending = False

    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ''

        if in_str:
            out.append(ch)
            if ch == '\\' and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue

        if ch in ("'", '"'):
            if space_pending and out and out[-1] not in '{}:;,()>~+':
                out.append(' ')
            space_pending = False
            in_str = ch
            out.append(ch)
            i += 1
            continue

        if ch == '/' and nxt == '*':
            i += 2
            while i < n - 1 and not (src[i] == '*' and src[i + 1] == '/'):
                i += 1
            i += 2
            continue

        if ch in ' \t\r\n\f':
            space_pending = True
            i += 1
            continue

        if ch == '(':
            if out and ''.join(out[-4:]).lower() == 'calc':
                in_calc += 1
            elif in_calc > 0:
                in_calc += 1
        elif ch == ')' and in_calc > 0:
            in_calc -= 1

        if space_pending and out:
            prev = out[-1]
            # Keep space inside calc(+/-), between identifier tokens, or before/after selectors
            if ch in '{}:;,>' or prev in '{}:;,>~':
                pass
            elif in_calc and (ch in '+-' or prev in '+-'):
                out.append(' ')
            elif ch == ')' or prev == '(':
                pass
            else:
                out.append(' ')
        space_pending = False

        if ch == '}' and out and out[-1] == ';':
            out.pop()
        out.append(ch)
        i += 1

    return ''.join(out).strip()


def _last_non_ws_token(out: list[str]) -> tuple[str, str]:
    """Return (last_char, last_identifier_or_empty) ignoring trailing whitespace."""
    j = len(out) - 1
    while j >= 0 and out[j] in (' ', '\n', '\t', '\r'):
        j -= 1
    if j < 0:
        return '', ''
    last_ch = out[j]
    if last_ch.isalnum() or last_ch in '_$':
        k = j
        chars = []
        while k >= 0:
            c = out[k]
            if c.isalnum() or c in '_$':
                chars.append(c)
                k -= 1
            elif c in (' ', '\n', '\t', '\r'):
                break
            else:
                # Could be a single multi-char token buffer from out
                if len(c) > 1:
                    word = ''.join(reversed(chars))
                    return last_ch, word
                break
        return last_ch, ''.join(reversed(chars))
    return last_ch, ''


def minify_js(src: str) -> str:
    """Safely strip JS comments and blank whitespace lines without breaking regex or ASI."""
    out = []
    i = 0
    n = len(src)
    template_stack = []  # stack of brace depths inside `${...}`

    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ''

        # Inside a template literal literal-text segment (not inside `${...}` expression)
        if template_stack and template_stack[-1] == 0:
            out.append(ch)
            if ch == '\\' and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '$' and nxt == '{':
                out.append('{')
                template_stack[-1] = 1
                i += 2
                continue
            if ch == '`':
                template_stack.pop()
            i += 1
            continue

        # Strings
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                c = src[i]
                out.append(c)
                if c == '\\' and i + 1 < n:
                    out.append(src[i + 1])
                    i += 2
                    continue
                if c == quote:
                    i += 1
                    break
                i += 1
            continue

        # Start of template literal
        if ch == '`':
            out.append(ch)
            template_stack.append(0)
            i += 1
            continue

        # Track `${ ... }` nested braces
        if template_stack and template_stack[-1] > 0:
            if ch == '{':
                template_stack[-1] += 1
            elif ch == '}':
                template_stack[-1] -= 1
                if template_stack[-1] == 0:
                    out.append('}')
                    i += 1
                    continue

        # Line comment //
        if ch == '/' and nxt == '/':
            i += 2
            while i < n and src[i] != '\n':
                i += 1
            continue

        # Block comment /* ... */
        if ch == '/' and nxt == '*':
            i += 2
            has_nl = False
            while i < n - 1 and not (src[i] == '*' and src[i + 1] == '/'):
                if src[i] == '\n':
                    has_nl = True
                i += 1
            i += 2
            if has_nl and out and out[-1] != '\n':
                out.append('\n')
            elif not has_nl and out and out[-1] not in (' ', '\n'):
                out.append(' ')
            continue

        # Regex literal vs division `/`
        if ch == '/':
            last_ch, word = _last_non_ws_token(out)
            is_regex = (
                last_ch == ''
                or last_ch in _REGEX_PREV_CHARS
                or word in _REGEX_PREV_KEYWORDS
            )
            if is_regex:
                out.append('/')
                i += 1
                in_cls = False
                while i < n:
                    c = src[i]
                    out.append(c)
                    if c == '\\' and i + 1 < n:
                        out.append(src[i + 1])
                        i += 2
                        continue
                    if c == '[':
                        in_cls = True
                    elif c == ']':
                        in_cls = False
                    elif c == '/' and not in_cls:
                        i += 1
                        break
                    elif c in '\r\n':
                        i += 1
                        break
                    i += 1
                continue

        # Collapse horizontal whitespace
        if ch in ' \t':
            i += 1
            while i < n and src[i] in ' \t':
                i += 1
            if out and out[-1] not in (' ', '\n'):
                out.append(' ')
            continue

        # Collapse consecutive newlines (keep single '\n' for ASI safety)
        if ch in '\r\n':
            i += 1
            while i < n and src[i] in ' \t\r\n':
                i += 1
            if out and out[-1] == ' ':
                out.pop()
            if out and out[-1] != '\n':
                out.append('\n')
            continue

        # Trim space right before punctuation when safe (never remove space before unary +/- inside expression)
        if ch in ';{}(),':
            if out and out[-1] == ' ':
                out.pop()
        out.append(ch)
        i += 1

    return ''.join(out).strip()


def get_minified_asset(abs_path: str, kind: str) -> bytes | None:
    """Return cached minified UTF-8 bytes for a .css or .js file."""
    try:
        st = os.stat(abs_path)
    except OSError:
        return None
    key = (abs_path, kind)
    with _LOCK:
        hit = _MIN_CACHE.get(key)
        if hit and hit[0] == st.st_mtime_ns:
            return hit[1]
    try:
        with open(abs_path, 'r', encoding='utf-8') as fh:
            text = fh.read()
        minified = minify_css(text) if kind == 'css' else minify_js(text)
        data = minified.encode('utf-8')
    except Exception:
        return None
    with _LOCK:
        if len(_MIN_CACHE) > 256:
            _MIN_CACHE.clear()
        _MIN_CACHE[key] = (st.st_mtime_ns, data)
    return data


def gzip_cached(cache_key: str | None, data: bytes) -> bytes:
    """Gzip payload with small bounded cache when cache_key is supplied."""
    if not cache_key:
        return gzip.compress(data, compresslevel=5)
    h = hash(data)
    with _LOCK:
        hit = _GZ_CACHE.get(cache_key)
        if hit and hit[0] == h:
            return hit[1]
    gz = gzip.compress(data, compresslevel=5)
    with _LOCK:
        if len(_GZ_CACHE) > 256:
            _GZ_CACHE.clear()
        _GZ_CACHE[cache_key] = (h, gz)
    return gz
