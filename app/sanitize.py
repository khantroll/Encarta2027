"""HTML and CSS sanitising for the content origin (E07, docs/THREAT_MODEL.md).

Archive HTML is untrusted. It is served from a separate origin with a strict CSP and rendered in a
script-less sandbox; this module is the third layer. It rebuilds each page from an allowlist so that:

- no script, event handler, plugin, frame, form, <base> or <meta> survives;
- no URL that could reach the network survives: only same-origin relative paths and #fragments are
  kept on src/href/srcset/url(). Remote links stay visible as text but are inert;
- no <link> other than a same-origin stylesheet survives, which removes DNS-prefetch, preconnect,
  prefetch, preload and prerender hints (CSP does not govern those);
- text and attribute values are re-escaped, so entity and encoding tricks cannot change the structure.

Standard library only. The parser is html.parser (lenient, never executes anything).
"""
import html
import re
from html.parser import HTMLParser

MAX_HTML_BYTES = 8 * 1024 * 1024  # sanitising is O(n); larger pages are refused (413)

# Tags kept (attributes filtered). Everything else is dropped, keeping its text, unless in DROP_WITH_CONTENT.
ALLOWED_TAGS = {
    "html", "head", "body", "title", "style", "link",
    "p", "div", "span", "a", "img", "picture", "source", "br", "hr", "wbr",
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "dl", "dt", "dd",
    "table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption", "colgroup", "col",
    "b", "i", "u", "em", "strong", "small", "sub", "sup", "s", "del", "ins", "mark", "q", "cite",
    "abbr", "dfn", "code", "pre", "kbd", "samp", "var", "bdi", "bdo", "time", "data", "ruby", "rt", "rp",
    "blockquote", "figure", "figcaption", "section", "article", "header", "footer", "nav", "aside",
    "main", "details", "summary", "center", "font", "big", "tt", "map", "area",
    # MathML presentation elements (Wikipedia math); no attributes beyond the global set
    "math", "mrow", "mi", "mo", "mn", "ms", "mtext", "mspace", "msup", "msub", "msubsup", "mfrac",
    "msqrt", "mroot", "mstyle", "mtable", "mtr", "mtd", "mover", "munder", "munderover", "mpadded",
    "mphantom", "menclose", "semantics", "annotation",
}
# Removed together with everything inside them.
DROP_WITH_CONTENT = {"script", "template", "iframe", "frame", "frameset", "object", "embed", "applet",
                     "svg", "noembed", "select", "textarea", "button", "audio", "video", "canvas",
                     "portal", "fencedframe", "xmp", "plaintext", "noframes"}
VOID = {"br", "hr", "wbr", "img", "source", "col", "link", "area", "meta", "base", "input"}

GLOBAL_ATTRS = {"id", "class", "title", "lang", "dir", "style", "role", "translate", "hidden"}
TAG_ATTRS = {
    "a": {"href", "name"},
    "img": {"src", "srcset", "sizes", "alt", "width", "height", "usemap", "loading", "decoding"},
    "source": {"srcset", "sizes", "media", "type", "width", "height"},
    "link": {"href", "rel", "media", "type"},
    "ol": {"start", "type", "reversed"}, "li": {"value", "type"}, "ul": {"type"},
    "td": {"colspan", "rowspan", "headers", "align", "valign", "width", "height", "bgcolor", "nowrap", "abbr"},
    "th": {"colspan", "rowspan", "headers", "scope", "align", "valign", "width", "height", "bgcolor", "nowrap", "abbr"},
    "table": {"border", "cellpadding", "cellspacing", "width", "align", "bgcolor", "summary"},
    "tr": {"align", "valign", "bgcolor"}, "col": {"span", "width", "align"}, "colgroup": {"span", "width"},
    "caption": {"align"}, "div": {"align"}, "p": {"align"}, "font": {"color", "size", "face"},
    "time": {"datetime"}, "data": {"value"}, "del": {"datetime"}, "ins": {"datetime"},
    "details": {"open"}, "bdo": {"dir"}, "map": {"name"}, "area": {"shape", "coords", "href", "alt"},
    "math": {"display"}, "annotation": {"encoding"},
}
URL_ATTRS = {"href", "src"}
_STRIP = re.compile(r"[\x00-\x20\x7f]")  # browsers ignore tab/newline/control chars inside URLs
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")


def safe_url(value: str) -> str | None:
    """Same-origin relative URL or fragment, else None. Anything with a scheme, '//' or a backslash is remote."""
    v = _STRIP.sub("", html.unescape(value))
    if not v:
        return None
    if "\\" in v or v.startswith("//") or _SCHEME.match(v):
        return None
    return value.strip()


def safe_srcset(value: str) -> str | None:
    parts = []
    for cand in value.split(","):
        bits = cand.strip().split()
        if not bits:
            continue
        if safe_url(bits[0]) is None:
            return None  # one remote candidate poisons the whole set
        parts.append(" ".join(bits))
    return ", ".join(parts) or None


# --- CSS -------------------------------------------------------------------------------------
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_CSS_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?|\\(.)", re.S)
_CSS_URL = re.compile(r"url\(\s*(\"[^\"]*\"|'[^']*'|[^)]*?)\s*\)", re.I)
_CSS_IMPORT = re.compile(r"@import[^;]*;?", re.I)
_CSS_BAD = re.compile(r"expression\s*\(|-moz-binding|behavior\s*:|javascript:|vbscript:|"
                      r"(?:-webkit-)?image-set\s*\(|cross-fade\s*\(|\bsrc\s*\(|@namespace|@font-face", re.I)
_CSS_BAD_DECL = re.compile(r"(?:" + _CSS_BAD.pattern + r")[^;{}]*", re.I)


def _css_unescape(css: str) -> str:
    def rep(m):
        if m.group(1):
            cp = int(m.group(1), 16)
            return chr(cp) if 0 < cp <= 0x10FFFF and not 0xD800 <= cp <= 0xDFFF else "\ufffd"
        return m.group(2)
    return _CSS_ESCAPE.sub(rep, css)


def sanitize_css(css: str) -> str:
    """Best effort; CSP is what actually blocks CSS-initiated fetches. Escapes are decoded first so that
    'u\\72l(' cannot hide a url(). Remote url() becomes 'none'; @import and risky constructs are removed."""
    css = _css_unescape(_CSS_COMMENT.sub("", css))
    css = _CSS_IMPORT.sub("", css)

    def url(m):
        target = m.group(1).strip("\"'")
        ok = safe_url(target)
        return f'url("{ok}")' if ok and '"' not in ok else "none"
    css = _CSS_URL.sub(url, css)
    css = _CSS_BAD_DECL.sub("", css)  # drop the whole declaration/prelude that uses a risky construct
    return css.replace("<", "\\3c ")  # never let style text close its element


# --- HTML ------------------------------------------------------------------------------------
class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = ["<!DOCTYPE html>"]
        self.skip = 0          # depth inside a DROP_WITH_CONTENT element
        self.skip_tag = None
        self.in_style = False
        self.open = []         # kept, non-void tags still open
        self.removed = {}      # tag -> count, for logging/tests

    def _count(self, what):
        self.removed[what] = self.removed.get(what, 0) + 1

    def _attrs(self, tag, attrs):
        allowed = GLOBAL_ATTRS | TAG_ATTRS.get(tag, set())
        out = []
        for name, value in attrs:
            name = name.lower()
            value = "" if value is None else value
            if name.startswith("aria-") or name.startswith("data-"):
                pass
            elif name not in allowed:
                self._count(f"@{name}")
                continue
            if name in URL_ATTRS:
                ok = safe_url(value)
                if ok is None:
                    self._count(f"@{name}=remote")
                    if tag == "a":
                        shown = value.strip()[:200]
                        web = re.match(r"(?i)https?://", shown)  # only echo ordinary web addresses
                        out.append(("title", "External link (not opened offline)" + (f": {shown}" if web else "")))
                        out.append(("class", "external-link"))
                    continue
                value = ok
            elif name == "srcset":
                ok = safe_srcset(value)
                if ok is None:
                    self._count("@srcset=remote")
                    continue
                value = ok
            elif name == "style":
                value = sanitize_css(value)
            out.append((name, value))
        # merge duplicate class/title introduced above (keep the first title, join classes)
        merged, seen = [], {}
        for n, v in out:
            if n in seen:
                if n == "class":
                    merged[seen[n]] = (n, merged[seen[n]][1] + " " + v)
                continue
            seen[n] = len(merged)
            merged.append((n, v))
        return "".join(f' {n}="{html.escape(v, quote=True)}"' for n, v in merged)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.skip:
            if tag == self.skip_tag:
                self.skip += 1
            return
        if tag in DROP_WITH_CONTENT:
            self._count(tag)
            if tag not in VOID:
                self.skip, self.skip_tag = 1, tag
            return
        if tag not in ALLOWED_TAGS:
            self._count(tag)
            return
        if tag == "link":
            d = {k.lower(): (v or "") for k, v in attrs}
            if d.get("rel", "").strip().lower() != "stylesheet" or safe_url(d.get("href", "")) is None:
                self._count(f"link[rel={d.get('rel', '')}]")
                return
        self.out.append(f"<{tag}{self._attrs(tag, attrs)}>")
        if tag == "style":
            self.in_style = True
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in VOID and not self.skip and self.open and self.open[-1] == tag.lower():
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.skip:
            if tag == self.skip_tag:
                self.skip -= 1
                if not self.skip:
                    self.skip_tag = None
            return
        if tag in VOID or tag not in self.open:
            return
        while self.open:  # close anything left open inside it, so output stays well nested
            t = self.open.pop()
            self.out.append(f"</{t}>")
            if t == "style":
                self.in_style = False
            if t == tag:
                break

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_style:
            self.out.append(sanitize_css(data))
        else:
            self.out.append(html.escape(data, quote=False))

    # comments, doctype, processing instructions and CDATA are dropped
    def handle_comment(self, data):
        self._count("comment")

    def handle_decl(self, decl):
        pass

    def handle_pi(self, data):
        self._count("pi")

    def unknown_decl(self, data):
        self._count("cdata")


def sanitize_html(data: bytes) -> tuple[bytes, dict]:
    """Return (clean UTF-8 HTML, counts of what was removed). Input is decoded as UTF-8 (ZIM HTML is UTF-8)."""
    p = _Sanitizer()
    p.feed(data.decode("utf-8", "replace"))
    p.close()
    if p.skip:  # unterminated dropped element: everything after it was swallowed, which is the safe choice
        p._count("unterminated")
    while p.open:
        p.out.append(f"</{p.open.pop()}>")
    return "".join(p.out).encode("utf-8"), p.removed
