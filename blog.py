"""Blog for getrapidrecall.com. Articles are read from the HeyCatch API each time the site is built.

Guide this follows: https://heycatch.ai/blog-agents.md

    /blog           index: every article, newest first (title, date, read time)
    /blog/{slug}    one article: key takeaways, table of contents, body, FAQ

Nothing here is a CMS. Articles are written and published in HeyCatch; the site only reads them.
They are never saved in this repository: the scheduled build (.github/workflows/deploy.yml) reads
them from the API and publishes the pages straight to GitHub Pages.

The key is the publishable `hck_lv_...` key, read from the HEYCATCH_API_KEY environment variable
(a GitHub Actions secret in production). It is sent only as the `key` query parameter.
"""
import html, json, os, re, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timezone
from html.parser import HTMLParser

API_BASE = os.environ.get("HEYCATCH_API_BASE", "https://api.heycatch.ai/v1").rstrip("/")
API_KEY = os.environ.get("HEYCATCH_API_KEY", "").strip()
PAGE_SIZE = 50            # the API's maximum
MAX_PAGES = 200           # stop at 10,000 articles rather than loop forever on a bad response
TIMEOUT = 20              # seconds per request
SITE_LANG = "en"
RTL_LANGS = {"ar", "he", "fa", "ur"}
SLUG_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")


class BlogError(Exception):
    """The articles could not be read. `kind` is "auth" (bad or revoked key) or "unavailable"."""
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


# ---------------------------------------------------------------- HeyCatch API

def _get(path, params=None, allow_404=False):
    """GET one API path and return the parsed JSON. Never puts the key in an error message."""
    query = urllib.parse.urlencode({**(params or {}), "key": API_KEY})
    req = urllib.request.Request(f"{API_BASE}{path}?{query}",
                                 headers={"Accept": "application/json", "User-Agent": "getrapidrecall-site-build"})
    retried = False
    while True:
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise BlogError("auth", "HeyCatch rejected the key (401). HEYCATCH_API_KEY must be the "
                                        "publishable hck_lv_... key, not the project's SDK key.") from None
            if e.code == 403:
                raise BlogError("auth", "HeyCatch says the key was revoked or the project was deleted (403).") from None
            if e.code == 404 and allow_404:
                return None
            if e.code == 429 and not retried:      # rate limited: wait as told, retry once, never loop
                try:
                    wait = float(e.headers.get("Retry-After", "5"))
                except ValueError:
                    wait = 5.0
                time.sleep(max(0.0, min(wait, 60.0)))
                retried = True
                continue
            if e.code >= 500 and not retried:
                time.sleep(2)
                retried = True
                continue
            raise BlogError("unavailable", f"HeyCatch API answered {e.code} for {path}.") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            if not retried:
                time.sleep(2)
                retried = True
                continue
            raise BlogError("unavailable", f"HeyCatch API could not be reached for {path}.") from None
        except ValueError:
            raise BlogError("unavailable", f"HeyCatch API sent something that is not JSON for {path}.") from None


def list_articles():
    """Every published article (list fields only), newest first."""
    if not API_KEY.startswith("hck_lv_"):     # never send some other secret (such as the SDK key) in a URL
        raise BlogError("auth", "HEYCATCH_API_KEY is not a publishable key: it should start with hck_lv_ "
                                "(the project's SDK key will not work).")
    found, seen, offset, total, received = [], set(), 0, None, 0
    for _ in range(MAX_PAGES):
        page = _get("/articles", {"limit": PAGE_SIZE, "offset": offset})
        if not isinstance(page, dict) or not isinstance(page.get("articles"), list):
            raise BlogError("unavailable", "HeyCatch API sent an article list in an unexpected shape.")
        received += len(page["articles"])
        for a in page["articles"]:
            slug = a.get("slug") if isinstance(a, dict) else None
            if not isinstance(slug, str) or not isinstance(a.get("title"), str) or not a["title"].strip():
                continue
            if not SLUG_OK.match(slug) or slug.lower() == "index":
                print(f"::warning::Skipped an article whose slug cannot be a page address: {slug!r}")
                continue
            if slug not in seen:
                seen.add(slug)
                found.append(a)
        total = page.get("total") if isinstance(page.get("total"), int) else None
        offset += PAGE_SIZE
        if not page["articles"] or total is None or offset >= total:
            break
    # One line in the build log, so "why is the blog empty?" can be answered from the run page.
    print(f"Blog: HeyCatch reports total={total}, sent {received} article(s), {len(found)} usable.")
    found.sort(key=lambda a: a["title"].lower())
    found.sort(key=_published_sort_key, reverse=True)
    return found


def get_article(slug):
    """One article with its content, or None when HeyCatch no longer has it (404)."""
    a = _get("/articles/" + urllib.parse.quote(slug, safe=""), allow_404=True)
    if a is None:
        return None
    for _ in range(2):                     # the article may arrive wrapped: {"article": {...}} or {"data": {...}}
        if isinstance(a, dict) and not isinstance(a.get("content_html"), str):
            inner = next((a[k] for k in ("article", "data", "result") if isinstance(a.get(k), dict)), None)
            if inner is None:
                break
            a = inner
    if not isinstance(a, dict) or not isinstance(a.get("content_html"), str):
        shape = ({k: type(v).__name__ for k, v in a.items()} if isinstance(a, dict) else type(a).__name__)
        raise BlogError("unavailable", f"HeyCatch API sent article {slug!r} in an unexpected shape "
                                       f"(field names and types only: {shape}).")
    return a


def list_signature(articles):
    """What decides whether the blog pages need rebuilding (used in the build fingerprint)."""
    keys = ("slug", "title", "meta_description", "published", "updated", "published_at", "updated_at",
            "read_time", "language")
    return [[a.get(k) for k in keys] for a in sorted(articles, key=lambda a: a["slug"])]


# ---------------------------------------------------------------- dates, language

def _parse_day(value):
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None


def _parse_time(value):
    if isinstance(value, str) and value.strip():
        try:
            t = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def published_day(a):
    return _parse_day(a.get("published")) or _parse_day(a.get("published_at"))


def updated_day(a):
    return _parse_day(a.get("updated")) or _parse_day(a.get("updated_at")) or published_day(a)


def _published_sort_key(a):
    t = _parse_time(a.get("published_at"))
    if t is None:
        d = published_day(a)
        t = datetime(d.year, d.month, d.day, tzinfo=timezone.utc) if d else datetime.min.replace(tzinfo=timezone.utc)
    return t


def meta_line(a):
    """'<time>December 3, 2026</time> · 6 min read' (either part is left out when unknown)."""
    parts = []
    d = published_day(a)
    if d:
        parts.append(f'<time datetime="{d.isoformat()}">{d:%B} {d.day}, {d.year}</time>')
    rt = a.get("read_time")
    if isinstance(rt, (int, float)) and not isinstance(rt, bool) and rt > 0:
        parts.append(f"{max(1, round(rt))} min read")
    return ' <span aria-hidden="true">·</span> '.join(parts)


def lang_attrs(a):
    """lang (only when it differs from the site's language) and dir="rtl" for right-to-left languages."""
    lang = a.get("language")
    if not isinstance(lang, str) or not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", lang.strip()):
        return ""
    lang = lang.strip()
    primary = lang.split("-")[0].lower()
    out = "" if primary == SITE_LANG else f' lang="{lang}"'
    return out + (' dir="rtl"' if primary in RTL_LANGS else "")


# ---------------------------------------------------------------- HTML sanitiser
# content_html is never placed on a page as it arrives. Only the elements and attributes listed
# here survive; everything else is removed (script, style, iframe, on* handlers, javascript: links,
# classes, inline styles, images, forms, embeds).

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
KEEP = HEADINGS | {
    "p", "ul", "ol", "li", "blockquote", "pre", "hr", "br",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
    "a", "strong", "em", "b", "i", "code", "sup", "sub", "s", "del", "ins", "mark", "kbd", "small",
    "dl", "dt", "dd",
}
VOID = {"br", "hr"}
# Removed together with everything inside them
DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "noscript", "template", "svg", "math",
                     "form", "button", "select", "textarea", "head", "title", "frameset", "applet",
                     "audio", "video", "canvas", "map", "picture"}
# (Elements with no closing tag, such as img, embed, input, link and meta, are simply not in KEEP.)
BLOCKS = HEADINGS | {"p", "ul", "ol", "blockquote", "pre", "hr", "table", "dl"}
SAFE_SCHEMES = {"http", "https", "mailto", "tel"}


def safe_url(value):
    """The link if it is safe to follow, else None (javascript:, data:, vbscript: and the like)."""
    if not isinstance(value, str):
        return None
    url = re.sub(r"[\x00-\x20\x7f]+", "", value)      # browsers ignore these inside a scheme
    if not url:
        return None
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.\-]*):", url)
    if m and m.group(1).lower() not in SAFE_SCHEMES:
        return None
    return value.strip()


def _clean_attrs(tag, attrs):
    out = []
    a = {k.lower(): (v if v is not None else "") for k, v in attrs}
    if tag == "a":
        href = safe_url(a.get("href"))
        if href:
            out.append(("href", href))
            if re.match(r"^(https?:)?//", href, re.I):
                out.append(("rel", "noopener"))
        if a.get("title"):
            out.append(("title", a["title"]))
    elif tag in HEADINGS:
        ident = a.get("id", "").strip()
        if ident and not re.search(r"\s", ident):
            out.append(("id", ident))          # ids are kept exactly as sent: the table of contents links to them
    elif tag in ("td", "th"):
        for k in ("colspan", "rowspan"):
            if a.get(k, "").isdigit() and 1 <= int(a[k]) <= 100:
                out.append((k, a[k]))
        if tag == "th" and a.get("scope") in ("row", "col", "rowgroup", "colgroup"):
            out.append(("scope", a["scope"]))
    elif tag == "ol":
        if re.fullmatch(r"-?\d{1,6}", a.get("start", "")):
            out.append(("start", a["start"]))
    return out


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tokens = []          # ("start", tag, attrs) | ("end", tag) | ("void", tag) | ("text", str)
        self.open = []            # kept elements that are open
        self.dropping = []        # open elements whose whole content is being removed

    def _close_to(self, tag):
        while self.open:
            t = self.open.pop()
            self.tokens.append(("end", t))
            if t == tag:
                break

    def handle_starttag(self, tag, attrs):
        if self.dropping:
            if tag in DROP_WITH_CONTENT:
                self.dropping.append(tag)
            return
        if tag in DROP_WITH_CONTENT:
            self.dropping.append(tag)
            return
        if tag not in KEEP:
            return                # unknown wrapper (div, span, section, img, ...): the tag goes, its text stays
        if tag in VOID:
            if tag == "hr" and "p" in self.open:
                self._close_to("p")
            self.tokens.append(("void", tag))
            return
        if tag in BLOCKS and "p" in self.open:
            self._close_to("p")   # <p>a<p>b is two paragraphs, as a browser reads it
        clean = _clean_attrs(tag, attrs)
        if tag == "a" and not any(k == "href" for k, _ in clean):
            return                # a link with no safe address is just text
        if tag == "li":
            for t in reversed(self.open):
                if t in ("ul", "ol"):
                    break
                if t == "li":
                    self._close_to("li")
                    break
        self.open.append(tag)
        self.tokens.append(("start", tag, clean))

    def handle_startendtag(self, tag, attrs):
        if tag in VOID:
            self.handle_starttag(tag, attrs)
        elif tag in KEEP and not self.dropping:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.dropping:
            if tag in self.dropping:
                while self.dropping.pop() != tag:
                    pass
            return
        if tag in VOID or tag not in KEEP:
            return
        if tag in self.open:
            self._close_to(tag)

    def handle_data(self, data):
        if not self.dropping and data:
            self.tokens.append(("text", data))

    def finish(self):
        self.close()
        while self.open:
            self.tokens.append(("end", self.open.pop()))
        return self.tokens


def _element_end(tokens, i):
    """Index of the end token that closes the start token at index i."""
    depth = 0
    for j in range(i, len(tokens)):
        if tokens[j][0] == "start":
            depth += 1
        elif tokens[j][0] == "end":
            depth -= 1
            if depth == 0:
                return j
    return len(tokens) - 1


def _text_of(tokens, i, j):
    return re.sub(r"\s+", " ", "".join(t[1] for t in tokens[i:j + 1] if t[0] == "text")).strip()


def _serialize(tokens):
    out = []
    for t in tokens:
        if t[0] == "text":
            out.append(html.escape(t[1], quote=False))
        elif t[0] == "raw":
            out.append(t[1])
        elif t[0] == "void":
            out.append(f"<{t[1]}>")
        elif t[0] == "end":
            out.append(f"</{t[1]}>")
        else:
            attrs = "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in t[2])
            out.append(f"<{t[1]}{attrs}>")
    return "".join(out)


TAKEAWAYS = re.compile(r"^key\s+takeaways?\b", re.I)


def render_content(content_html, title=""):
    """Sanitise an article's content_html and put the table of contents in its place.

    Returns the HTML for the article body: Key takeaways (when the article has them), then the
    table of contents, then the rest of the content.
    """
    p = _Sanitizer()
    p.feed(content_html or "")
    tokens = p.finish()

    # The page title is the only <h1>. An <h1> repeating the title is removed; any other becomes an <h2>.
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t[0] == "start" and t[1] == "h1":
            j = _element_end(tokens, i)
            if _text_of(tokens, i, j).casefold() == re.sub(r"\s+", " ", title).strip().casefold():
                del tokens[i:j + 1]
                continue
            tokens[i] = ("start", "h2", t[2])
            tokens[j] = ("end", "h2")
        i += 1

    # Table of contents: one link per <h2> that has an id, in order, except the FAQ heading.
    toc = []
    for i, t in enumerate(tokens):
        if t[0] == "start" and t[1] == "h2":
            ident = dict(t[2]).get("id")
            text = _text_of(tokens, i, _element_end(tokens, i))
            if ident and ident != "faq" and text:
                toc.append((ident, text))
    toc_html = ""
    if toc:
        links = "".join(f'<li><a href="#{html.escape(urllib.parse.quote(ident, safe="-._~!$&()*+,;=:@/?"), quote=True)}">'
                        f"{html.escape(text, quote=False)}</a></li>" for ident, text in toc)
        toc_html = (f'<nav class="post-toc" aria-labelledby="rr-toc"><h2 id="rr-toc">Table of contents</h2>'
                    f"<ol>{links}</ol></nav>")

    # Key takeaways: an <h2> with no id, followed by a list. The table of contents goes right after that list.
    first = next((i for i, t in enumerate(tokens) if t[0] != "text" or t[1].strip()), None)
    head = None
    for i, t in enumerate(tokens):
        if t[0] == "start" and t[1] == "h2" and not dict(t[2]).get("id"):
            if TAKEAWAYS.match(_text_of(tokens, i, _element_end(tokens, i))) or i == first:
                head = i
            break                 # only the first id-less <h2> can be the takeaways heading
    cut = None
    if head is not None:
        j = _element_end(tokens, head) + 1
        while j < len(tokens):
            t = tokens[j]
            if t[0] == "start" and t[1] in ("ul", "ol"):
                cut = _element_end(tokens, j)
                break
            if (t[0] == "start" and t[1] in HEADINGS | {"table"}) or (t[0] == "text" and t[1].strip()):
                break             # something other than a list follows the heading: not a takeaways block
            if t[0] == "start" and t[1] == "p":
                j = _element_end(tokens, j)   # a short lead-in sentence before the list is fine
            j += 1
    if cut is not None:
        tokens = (tokens[:head] + [("raw", '<section class="takeaways">')] + tokens[head:cut + 1]
                  + [("raw", "</section>" + toc_html)] + tokens[cut + 1:])
    elif toc_html:
        tokens = [("raw", toc_html)] + tokens

    # Wide tables scroll sideways inside their own box instead of stretching the page on a phone.
    out, depth = [], 0
    for t in tokens:
        if t[0] == "start" and t[1] == "table":
            if depth == 0:
                out.append(("raw", '<div class="table-scroll" role="region" aria-label="Table" tabindex="0">'))
            depth += 1
            out.append(t)
        elif t[0] == "end" and t[1] == "table":
            out.append(t)
            depth -= 1
            if depth == 0:
                out.append(("raw", "</div>"))
        else:
            out.append(t)
    return _serialize(out).strip()


# ---------------------------------------------------------------- structured data

def jsonld_script(article, canonical):
    """The article's JSON-LD for <head>, or "" when HeyCatch sent none."""
    data = article.get("jsonLd")
    if not isinstance(data, dict) or not data:
        return ""
    data = dict(data)
    if not data.get("url"):
        data["url"] = canonical
        data["mainEntityOfPage"] = canonical
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>'
