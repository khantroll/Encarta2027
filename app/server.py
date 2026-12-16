"""Two loopback HTTP servers: the app shell and an isolated content origin.

Shell origin  http://127.0.0.1:SHELL_PORT   trusted UI (our HTML/JS only)
Content origin http://127.0.0.1:CONTENT_PORT  untrusted archive bytes, framed by the shell in a
                                              sandbox with no scripts/forms/popups/top-navigation.
Different ports mean different origins. Archive HTML is never rendered in the shell origin, and
HTML/CSS is sanitised (app/sanitize.py) before the content origin serves it. Threat model and the
remaining gates before production use: docs/THREAT_MODEL.md.
"""
import argparse
import html
import json
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.provider import (EntryNotFound, InvalidRequest, KiwixServeProvider, ProviderError)
from app.sanitize import MAX_HTML_BYTES, sanitize_css, sanitize_html

LOOPBACK = "127.0.0.1"
STATIC = Path(__file__).parent / "static"
# Only these types are served from the content origin; anything else is refused (415).
ALLOWED_MIME = {"text/html", "text/css", "image/png", "image/jpeg", "image/gif", "image/webp",
                "image/svg+xml"}  # no fonts: opaque-origin frames need CORS for them
# Per-type size caps on the content origin (the provider already caps every entry at 20 MB).
MAX_BYTES = {"text/html": MAX_HTML_BYTES, "text/css": 1024 * 1024}
# Browser features the content origin never needs.
PERMISSIONS_POLICY = ", ".join(f"{f}=()" for f in (
    "accelerometer", "autoplay", "camera", "clipboard-read", "clipboard-write", "display-capture",
    "fullscreen", "geolocation", "gyroscope", "magnetometer", "microphone", "midi", "payment",
    "publickey-credentials-get", "screen-wake-lock", "usb", "xr-spatial-tracking"))


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def q_(path: str) -> str:
    return urllib.parse.quote(path, safe="/")


class _Base(BaseHTTPRequestHandler):
    server_version = "Encarta2027"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):  # quiet
        pass

    def _host_ok(self) -> bool:
        """DNS-rebinding guard: only answer to our own loopback host:port."""
        return self.headers.get("Host", "") == f"{LOOPBACK}:{self.server.server_port}"

    def send(self, status, ctype, body: bytes, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-DNS-Prefetch-Control", "off")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def redirect(self, location, headers=None):
        self.send(302, "text/plain; charset=utf-8", b"", {"Location": location, **(headers or {})})

    do_HEAD = lambda self: self.do_GET()  # noqa: E731

    def do_POST(self):
        self.send(405, "text/plain; charset=utf-8", b"read-only", {"Allow": "GET, HEAD"})

    do_PUT = do_DELETE = do_PATCH = do_POST


class ShellHandler(_Base):
    def csp(self):
        return ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
                f"frame-src http://{LOOPBACK}:{self.server.content_port}; form-action 'self'; "
                "base-uri 'none'; frame-ancestors 'none'")

    def search_form(self, book="", q=""):
        try:
            books = [a.name for a in self.server.provider.list_archives()]
        except ProviderError:
            return ""
        if not books:
            return ""
        book = book if book in books else books[0]
        picker = (f'<input type="hidden" name="book" value="{esc(book)}">' if len(books) == 1 else
                  '<label class="sr" for="book">Archive</label><select id="book" name="book">'
                  + "".join(f'<option{" selected" if b == book else ""}>{esc(b)}</option>' for b in books)
                  + "</select>")
        return ('<form action="/search" method="get" role="search" id="search">'
                '<label class="sr" for="q">Search</label>' + picker +
                f'<input id="q" name="q" type="search" autocomplete="off" role="combobox" aria-expanded="false" '
                f'aria-controls="suggestions" aria-autocomplete="list" value="{esc(q)}">'
                '<button type="submit">Search</button><ul id="suggestions" role="listbox" hidden></ul></form>')

    def pack_state(self):
        """Offline pack state for the header: how many archives this server can read."""
        try:
            n = len(self.server.provider.list_archives())
        except ProviderError:
            return "Offline · pack state unavailable"
        return f"Offline · {n} archive{'s' if n != 1 else ''} installed"

    def page(self, status, title, body, book="", q="", section=None, crumbs=()):
        from app.discovery import crumbs_html, nav_html  # local import: discovery builds on this module
        extra = self.search_form(book, q)
        doc = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{esc(title)}</title>'
               '<meta name="viewport" content="width=device-width, initial-scale=1">'
               '<link rel="stylesheet" href="/static/shell.css"><script src="/static/shell.js" defer></script></head>'
               '<body><a class="skip" href="#main">Skip to content</a>'
               '<header class="top"><div class="history">'
               '<button type="button" id="back" aria-label="Back">&larr; Back</button>'
               '<button type="button" id="forward" aria-label="Forward">Forward &rarr;</button></div>'
               f'{extra}<p class="pack-state" role="status">{esc(self.pack_state())}</p></header>'
               f'{nav_html(section)}'
               f'<div class="sub">{crumbs_html(list(crumbs))}</div>'
               f'<main id="main" tabindex="-1">{body}</main></body></html>')
        self.send(status, "text/html; charset=utf-8", doc.encode(), {"Content-Security-Policy": self.csp(),
                                                                    "Cache-Control": "no-store"})

    def error(self, status, message):
        self.page(status, "Error", f'<h1>Not available</h1><p role="alert">{esc(message)}</p>'
                                    '<p><a href="/">Back to home</a></p>')

    def do_GET(self):
        if not self._host_ok():
            return self.send(421, "text/plain; charset=utf-8", b"misdirected request")
        url = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(url.path)
        prov = self.server.provider
        try:
            if path in ("/static/shell.js", "/static/shell.css"):
                f = STATIC / path.rsplit("/", 1)[1]
                ctype = "text/javascript" if f.suffix == ".js" else "text/css"
                return self.send(200, ctype + "; charset=utf-8", f.read_bytes(),
                                 {"Content-Security-Policy": "default-src 'none'"})
            if path.startswith("/wireframes/") and path.count("/") == 2:
                return self.wireframe(path[len("/wireframes/"):])
            if path == "/" or not path.startswith(("/search", "/suggest", "/read/")):
                from app.discovery import route
                result = route(path, self.archives_html(prov))
                if result == "missing":
                    return self.error(404, "Page not found.")
                if result is not None:
                    st, title, section, crumbs, body = result
                    return self.page(st, title, body, section=section, crumbs=crumbs)
                if path != "/":
                    return self.error(404, "Page not found.")
            if path == "/search":
                return self.search(prov, urllib.parse.parse_qs(url.query))
            if path == "/suggest":
                return self.suggest(prov, urllib.parse.parse_qs(url.query))
            if path.startswith("/read/"):
                return self.read(prov, path[len("/read/"):])
            return self.error(404, "Page not found.")
        except EntryNotFound as e:
            self.error(404, f"Entry not found: {e}")
        except InvalidRequest as e:
            self.error(400, str(e))
        except ProviderError as e:
            self.error(502, f"The archive backend failed: {e}")

    def wireframe(self, name):
        from app.discovery import WIREFRAME_PAGES, WIREFRAMES
        if name not in {f"{n}.svg" for n in WIREFRAME_PAGES}:
            return self.error(404, "Page not found.")
        self.send(200, "image/svg+xml; charset=utf-8", (WIREFRAMES / name).read_bytes(),
                  {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                   "Cache-Control": "no-store"})

    def archives_html(self, prov):
        items = "".join(
            f'<li><a href="/read/{esc(q_(a.name))}/{esc(q_(prov.main_path(a.name)))}">{esc(a.title or a.name)}</a>'
            f' <span class="muted">{esc(a.description)}</span></li>' for a in prov.list_archives())
        return f"<ul>{items or '<li>No archives installed.</li>'}</ul>"

    @staticmethod
    def param(params, name, default="", maxlen=500):
        return (params.get(name) or [default])[0][:maxlen]

    def search(self, prov, params):
        book, q = self.param(params, "book", maxlen=100), self.param(params, "q")
        try:
            start = max(0, int(self.param(params, "start", "0", 9)))
            n = min(50, max(1, int(self.param(params, "n", "10", 3))))
        except ValueError:
            return self.error(400, "Invalid paging parameters.")
        if not book:
            book = next((a.name for a in prov.list_archives()), "")
        if not q.strip():
            return self.page(200, "Search", "<h1>Search</h1><p>Type a word or title above.</p>", book, q)
        res = prov.search(book, q, start, n)
        items = "".join(
            f'<li><a href="/read/{esc(q_(book))}/{esc(q_(h.path))}">{esc(h.title or h.path)}</a>'
            + (f'<p class="snippet">{esc(h.snippet)}</p>' if h.snippet else "") + "</li>" for h in res.hits)
        base = f"/search?book={urllib.parse.quote(book)}&q={urllib.parse.quote(q)}&n={n}"
        pager = ""
        if res.start > 0:
            pager += f'<a rel="prev" href="{esc(f"{base}&start={max(0, res.start - n)}")}">Previous</a> '
        if res.has_more:
            pager += f'<a rel="next" href="{esc(f"{base}&start={res.start + n}")}">Next</a>'
        notice = ('<p class="notice" role="status">This archive has no full-text index, so only matching '
                  'titles are shown.</p>' if res.mode == "title" else "")
        body = (f"<h1>Results for “{esc(q)}”</h1>{notice}" +
                (f'<ol class="results" start="{res.start + 1}">{items}</ol>' if res.hits else
                 '<p role="status">No results.</p>') + f'{f'<nav aria-label="Pages">{pager}</nav>' if pager else ""}')
        self.page(200, f"Search: {q}", body, book, q)

    def suggest(self, prov, params):
        book, term = self.param(params, "book", maxlen=100), self.param(params, "term")
        out = [{"title": s.title, "path": s.path} for s in prov.suggest(book, term, 8)] if term.strip() else []
        self.send(200, "application/json", json.dumps(out).encode(),
                  {"Content-Security-Policy": "default-src 'none'", "Cache-Control": "no-store"})

    def read(self, prov, rest):
        book, _, entry_path = rest.partition("/")
        if not entry_path:
            return self.redirect(f"/read/{q_(book)}/{q_(prov.main_path(book))}")
        entry = prov.get_entry(book, entry_path)  # raises EntryNotFound with a clear message
        if entry.path != entry_path:  # redirect entry: send the browser to the canonical URL
            return self.redirect(f"/read/{q_(book)}/{q_(entry.path)}")
        src = f"http://{LOOPBACK}:{self.server.content_port}/a/{q_(book)}/{q_(entry.path)}"
        self.page(200, entry.path, book=book, section="Library",
                  crumbs=[("Home", "/"), ("Library", "/library"), (entry.path, None)], body=
                  f'<iframe id="article" title="Article: {esc(entry.path)}" sandbox="" '
                  f'referrerpolicy="no-referrer" src="{esc(src)}"></iframe>')


class ContentHandler(_Base):
    def csp(self):
        # default-src 'none' already covers script, connect, font, media, object, frame, worker and
        # manifest; they are repeated so the policy reads the same in every browser and in review.
        return ("default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; "
                "script-src 'none'; connect-src 'none'; font-src 'none'; media-src 'none'; object-src 'none'; "
                "frame-src 'none'; child-src 'none'; worker-src 'none'; manifest-src 'none'; "
                "sandbox; base-uri 'none'; form-action 'none'; "
                f"frame-ancestors http://{LOOPBACK}:{self.server.shell_port}")

    def headers_for_content(self):
        return {"Content-Security-Policy": self.csp(), "Cache-Control": "no-store",
                "Permissions-Policy": PERMISSIONS_POLICY, "Cross-Origin-Opener-Policy": "same-origin"}
        # No Cross-Origin-Resource-Policy: the sandboxed frame has an opaque origin, so even
        # "same-site" would block its own stylesheet and images.

    def fail(self, status, message):
        body = f"<!DOCTYPE html><meta charset=utf-8><title>Error</title><p>{esc(message)}</p>".encode()
        self.send(status, "text/html; charset=utf-8", body, self.headers_for_content())

    def do_GET(self):
        if not self._host_ok():
            return self.send(421, "text/plain; charset=utf-8", b"misdirected request")
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        parts = path.split("/", 3)  # ['', 'a', book, entry]
        if len(parts) != 4 or parts[1] != "a":
            return self.fail(404, "Not found.")
        try:
            entry = self.server.provider.get_entry(parts[2], parts[3])
        except EntryNotFound:
            return self.fail(404, "This entry does not exist in the archive.")
        except InvalidRequest:
            return self.fail(400, "Invalid entry path.")
        except ProviderError:
            return self.fail(502, "The archive backend failed.")
        if entry.path != parts[3]:
            return self.redirect(f"/a/{q_(parts[2])}/{q_(entry.path)}")
        if entry.mime not in ALLOWED_MIME:
            return self.fail(415, f"Content type {entry.mime or 'unknown'} is not served.")
        if len(entry.data) > MAX_BYTES.get(entry.mime, len(entry.data)):
            return self.fail(413, f"Entry is larger than the {MAX_BYTES[entry.mime]:,} byte limit for {entry.mime}.")
        data, charset = entry.data, ""
        if entry.mime == "text/html":
            data, charset = sanitize_html(data)[0], "; charset=utf-8"
        elif entry.mime == "text/css":
            data, charset = sanitize_css(data.decode("utf-8", "replace")).encode("utf-8"), "; charset=utf-8"
        self.send(200, entry.mime + charset, data, self.headers_for_content())


def make_servers(provider, shell_port=0, content_port=0):
    """Bind both servers to loopback. Port 0 picks free ports (tests)."""
    shell = ThreadingHTTPServer((LOOPBACK, shell_port), ShellHandler)
    content = ThreadingHTTPServer((LOOPBACK, content_port), ContentHandler)
    for s in (shell, content):
        s.provider = provider
        s.daemon_threads = True
    shell.content_port = content.server_port
    content.shell_port = shell.server_port
    return shell, content


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--zim", required=True, nargs="+")
    ap.add_argument("--kiwix-serve", default="kiwix-serve")
    ap.add_argument("--port", type=int, default=8700, help="shell origin port")
    ap.add_argument("--content-port", type=int, default=8701)
    ap.add_argument("--upstream-port", type=int, default=8702, help="kiwix-serve loopback port")
    a = ap.parse_args()
    kiwix = subprocess.Popen([a.kiwix_serve, "-i", LOOPBACK, "-p", str(a.upstream_port), *a.zim],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):  # wait until kiwix-serve accepts connections
            if kiwix.poll() is not None:
                sys.exit("kiwix-serve exited; is the port free and the ZIM readable?")
            try:
                socket.create_connection((LOOPBACK, a.upstream_port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        shell, content = make_servers(KiwixServeProvider(a.upstream_port), a.port, a.content_port)
        threading.Thread(target=content.serve_forever, daemon=True).start()
        print(f"open http://{LOOPBACK}:{shell.server_port}/", flush=True)
        shell.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        kiwix.terminate()


if __name__ == "__main__":
    sys.exit(main())
