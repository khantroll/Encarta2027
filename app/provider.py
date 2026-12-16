"""Content provider interface (ADR 0001) and its kiwix-serve implementation.

The interface is backend independent: a direct libzim provider can replace the kiwix-serve one
without touching the UI. Everything kiwix-serve returns is untrusted data. Search-result HTML is
parsed here, behind the interface, and is TEMPORARY (ADR 0001: no permanent HTML scraping).
"""
import html
import http.client
import json
import re
import threading
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Protocol

MAX_ENTRY_BYTES = 20 * 1024 * 1024
BOOK_RE = re.compile(r"[A-Za-z0-9._-]{1,100}")
# Still percent-encoded after one decode: '.', '/', '\', NUL or '%' itself. Rejected as encoding tricks.
_DOUBLE_ENCODED = re.compile(r"%(2e|2f|5c|00|25)", re.I)
_UPSTREAM_SLOTS = threading.BoundedSemaphore(8)  # cap concurrent upstream calls (each may buffer MAX_ENTRY_BYTES)


class ProviderError(Exception):
    pass


class EntryNotFound(ProviderError):
    pass


class InvalidRequest(ProviderError):
    pass


@dataclass(frozen=True)
class Archive:
    name: str
    title: str
    description: str
    language: str
    has_fulltext_index: bool


@dataclass(frozen=True)
class Entry:
    path: str  # canonical path (redirects resolved), not percent-encoded
    mime: str
    data: bytes


@dataclass(frozen=True)
class SearchHit:
    title: str
    path: str
    snippet: str  # plain text, never HTML


@dataclass(frozen=True)
class SearchPage:
    hits: list
    start: int
    page_length: int
    has_more: bool
    mode: str  # "fulltext" or "title" (no full-text index: degraded)


@dataclass(frozen=True)
class Suggestion:
    title: str
    path: str


@dataclass(frozen=True)
class Capabilities:
    fulltext_search: bool
    suggestions: bool


class Provider(Protocol):
    def list_archives(self) -> list: ...
    def metadata(self, book: str, key: str) -> str: ...
    def main_path(self, book: str) -> str: ...
    def get_entry(self, book: str, path: str) -> Entry: ...
    def search(self, book: str, query: str, start: int = 0, page_length: int = 10) -> SearchPage: ...
    def suggest(self, book: str, term: str, limit: int = 10) -> list: ...
    def capabilities(self, book: str) -> Capabilities: ...


def check_book(book: str) -> str:
    if not BOOK_RE.fullmatch(book) or book.startswith("."):
        raise InvalidRequest(f"invalid archive name {book!r}")
    return book


def check_path(path: str) -> str:
    """Entry paths are data, not filesystem paths, but reject anything that could confuse a backend."""
    if (not path or len(path) > 1000 or path.startswith("/") or "\\" in path
            or any(ord(c) < 32 or ord(c) == 127 for c in path)
            or any(seg in ("..", ".") for seg in path.split("/"))
            or _DOUBLE_ENCODED.search(path)):
        raise InvalidRequest(f"invalid entry path {path!r}")
    return path


class _ResultParser(HTMLParser):
    """Extracts (href, title, snippet) from kiwix-serve's results list. Text only; nothing is executed."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hits, self._in_results, self._cur, self._field = [], False, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div" and "results" in (a.get("class") or "").split():
            self._in_results = True
        elif self._in_results and tag == "li":
            self._cur = {"href": None, "title": "", "snippet": ""}
        elif self._cur is not None and tag == "a" and self._cur["href"] is None:
            self._cur["href"], self._field = a.get("href"), "title"
        elif self._cur is not None and tag == "cite":
            self._field = "snippet"

    def handle_endtag(self, tag):
        if tag in ("a", "cite"):
            self._field = None
        elif tag == "li" and self._cur is not None:
            self.hits.append(self._cur)
            self._cur = None

    def handle_data(self, data):
        if self._cur is not None and self._field:
            self._cur[self._field] += data


class KiwixServeProvider:
    """Talks to a loopback kiwix-serve. `host` must be a loopback address (no user-supplied upstreams)."""

    def __init__(self, port: int, host: str = "127.0.0.1", timeout: float = 10.0):
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise ValueError("kiwix-serve upstream must be loopback")
        self.host, self.port, self.timeout = host, port, timeout

    def _get(self, path: str, limit: int = MAX_ENTRY_BYTES):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            _UPSTREAM_SLOTS.acquire()
            conn.request("GET", path)
            r = conn.getresponse()
            body = r.read(limit + 1)
            if len(body) > limit:
                raise ProviderError("entry exceeds size limit")
            return r.status, r.getheader("Content-Type") or "", r.getheader("Location"), body
        except (OSError, http.client.HTTPException) as e:
            raise ProviderError(f"kiwix-serve unreachable: {e}") from e
        finally:
            _UPSTREAM_SLOTS.release()
            conn.close()

    def list_archives(self):
        status, _, _, body = self._get("/catalog/v2/entries", 2_000_000)
        if status != 200:
            raise ProviderError(f"catalog returned {status}")
        ns = {"a": "http://www.w3.org/2005/Atom"}
        out = []
        try:
            entries = ET.fromstring(body).findall("a:entry", ns)
        except ET.ParseError as e:
            raise ProviderError(f"unexpected catalog response: {e}") from e
        for e in entries:
            g = lambda t: (e.findtext(f"a:{t}", "", ns) or "")
            out.append(Archive(g("name"), g("title"), g("summary"), g("language"),
                               "_ftindex:yes" in g("tags").split(";")))
        return out

    def metadata(self, book, key):
        status, _, _, body = self._get(f"/raw/{check_book(book)}/meta/{urllib.parse.quote(key, safe='')}", 100_000)
        if status != 200:
            raise EntryNotFound(f"no metadata {key!r}")
        return body.decode("utf-8", "replace")

    def main_path(self, book):
        # /content/BOOK is a private kiwix-serve interface (ADR 0001); isolated here.
        status, _, loc, _ = self._get(f"/content/{check_book(book)}", 1000)
        prefix = f"/content/{book}/"
        if status != 302 or not loc or not loc.startswith(prefix):
            raise EntryNotFound(f"archive {book!r} has no main page")
        return urllib.parse.unquote(loc[len(prefix):])

    def get_entry(self, book, path):
        check_book(book)
        check_path(path)
        for _ in range(2):  # at most one redirect hop
            status, ctype, loc, body = self._get(f"/raw/{book}/content/{urllib.parse.quote(path)}")
            if status == 302 and loc and loc.startswith(f"/content/{book}/"):
                path = check_path(urllib.parse.unquote(loc[len(f"/content/{book}/"):]))
                continue
            if status == 404:
                raise EntryNotFound(f"{book}/{path} not found")
            if status != 200:
                raise ProviderError(f"kiwix-serve returned {status} for {book}/{path}")
            return Entry(path, ctype.split(";")[0].strip().lower(), body)
        raise ProviderError("redirect chain too long")

    def capabilities(self, book):
        arch = next((a for a in self.list_archives() if a.name == check_book(book)), None)
        if arch is None:
            raise EntryNotFound(f"unknown archive {book!r}")
        return Capabilities(fulltext_search=arch.has_fulltext_index, suggestions=True)

    def suggest(self, book, term, limit=10):
        q = urllib.parse.urlencode({"content": check_book(book), "term": term, "count": limit})
        status, _, _, body = self._get(f"/suggest?{q}", 1_000_000)
        if status != 200:
            raise ProviderError(f"suggest returned {status}")
        try:
            items = [s for s in json.loads(body) if s.get("kind") == "path"]
            out = [Suggestion(html.unescape(re.sub(r"<[^>]*>", "", s["value"])), check_path(s["path"]))
                   for s in items]
        except (ValueError, KeyError, TypeError, AttributeError) as e:  # bad JSON/shape/path from upstream
            raise ProviderError(f"unexpected suggest response: {e}") from e
        return out[:limit]

    def search(self, book, query, start=0, page_length=10):
        check_book(book)
        if not query.strip() or len(query) > 500 or not 0 <= start <= 5000 or not 1 <= page_length <= 100:
            raise InvalidRequest("bad search parameters")
        if not self.capabilities(book).fulltext_search:  # degrade to title search, say so
            hits = [SearchHit(s.title, s.path, "") for s in self.suggest(book, query, start + page_length + 1)]
            return SearchPage(hits[start:start + page_length], start, page_length,
                              len(hits) > start + page_length, "title")
        q = urllib.parse.urlencode({"books.name": book, "pattern": query, "start": start + 1,  # kiwix-serve counts from 1
                                    "pageLength": page_length + 1})  # +1 to learn if another page exists
        status, _, _, body = self._get(f"/search?{q}", 2_000_000)
        if status != 200:
            raise ProviderError(f"search returned {status}")
        p = _ResultParser()
        p.feed(body.decode("utf-8", "replace"))
        prefix = f"/content/{book}/"
        hits = []
        for h in p.hits:
            if h["href"] and h["href"].startswith(prefix):
                try:
                    path = check_path(urllib.parse.unquote(h["href"][len(prefix):]))
                except InvalidRequest:
                    continue  # never pass an unvalidated upstream path to the UI
                hits.append(SearchHit(" ".join(h["title"].split()), path, " ".join(h["snippet"].split())))
        return SearchPage(hits[:page_length], start, page_length, len(hits) > page_length, "fulltext")
