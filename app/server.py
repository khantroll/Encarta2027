"""Two loopback HTTP servers: the app shell and an isolated content origin.

Shell origin  http://127.0.0.1:SHELL_PORT   trusted UI (our HTML/JS only)
Content origin http://127.0.0.1:CONTENT_PORT  untrusted archive bytes, framed by the shell in a
                                              sandbox with no scripts/forms/popups/top-navigation.
Different ports mean different origins. Archive HTML is never rendered in the shell origin.
Do not use for production rendering before the threat model in #7.
"""
import argparse
import html
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.provider import (EntryNotFound, InvalidRequest, KiwixServeProvider, ProviderError)

LOOPBACK = "127.0.0.1"
STATIC = Path(__file__).parent / "static"
# Only these types are served from the content origin; anything else is refused (415).
ALLOWED_MIME = {"text/html", "text/css", "image/png", "image/jpeg", "image/gif", "image/webp",
                "image/svg+xml"}  # no fonts: opaque-origin frames need CORS for them


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def q(path: str) -> str:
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

    def page(self, status, title, body, extra=""):
        doc = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{esc(title)}</title>'
               '<meta name="viewport" content="width=device-width, initial-scale=1">'
               '<link rel="stylesheet" href="/static/shell.css"><script src="/static/shell.js" defer></script></head>'
               '<body><a class="skip" href="#main">Skip to content</a>'
               '<nav aria-label="Primary"><a href="/">Home</a>'
               '<button type="button" id="back">Back</button><button type="button" id="forward">Forward</button>'
               f'{extra}</nav><main id="main">{body}</main></body></html>')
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
            if path == "/":
                return self.home(prov)
            if path.startswith("/read/"):
                return self.read(prov, path[len("/read/"):])
            return self.error(404, "Page not found.")
        except EntryNotFound as e:
            self.error(404, f"Entry not found: {e}")
        except InvalidRequest as e:
            self.error(400, str(e))
        except ProviderError as e:
            self.error(502, f"The archive backend failed: {e}")

    def home(self, prov):
        items = "".join(
            f'<li><a href="/read/{esc(q(a.name))}/{esc(q(prov.main_path(a.name)))}">{esc(a.title or a.name)}</a>'
            f' <span class="muted">{esc(a.description)}</span></li>' for a in prov.list_archives())
        self.page(200, "Home", f"<h1>Archives</h1><ul>{items or '<li>No archives installed.</li>'}</ul>")

    def read(self, prov, rest):
        book, _, entry_path = rest.partition("/")
        if not entry_path:
            return self.redirect(f"/read/{q(book)}/{q(prov.main_path(book))}")
        entry = prov.get_entry(book, entry_path)  # raises EntryNotFound with a clear message
        if entry.path != entry_path:  # redirect entry: send the browser to the canonical URL
            return self.redirect(f"/read/{q(book)}/{q(entry.path)}")
        src = f"http://{LOOPBACK}:{self.server.content_port}/a/{q(book)}/{q(entry.path)}"
        self.page(200, entry.path,
                  f'<iframe id="article" title="Article: {esc(entry.path)}" sandbox="" '
                  f'referrerpolicy="no-referrer" src="{esc(src)}"></iframe>')


class ContentHandler(_Base):
    def csp(self):
        return ("default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; "
                "sandbox; base-uri 'none'; form-action 'none'; "
                f"frame-ancestors http://{LOOPBACK}:{self.server.shell_port}")

    def fail(self, status, message):
        body = f"<!DOCTYPE html><meta charset=utf-8><title>Error</title><p>{esc(message)}</p>".encode()
        self.send(status, "text/html; charset=utf-8", body, {"Content-Security-Policy": self.csp()})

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
            return self.redirect(f"/a/{q(parts[2])}/{q(entry.path)}")
        if entry.mime not in ALLOWED_MIME:
            return self.fail(415, f"Content type {entry.mime or 'unknown'} is not served.")
        charset = "; charset=utf-8" if entry.mime in ("text/html", "text/css") else ""
        self.send(200, entry.mime + charset, entry.data,
                  {"Content-Security-Policy": self.csp(), "Cache-Control": "no-store"})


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
