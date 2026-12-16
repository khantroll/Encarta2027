"""E07 on the content origin: sanitised HTML/CSS, strict headers, MIME and size limits, encoded paths."""
import threading
import unittest
import urllib.parse

from support import BOOK, Stack, fixture_zim  # noqa: E402
from app.provider import Entry, EntryNotFound, check_path  # noqa: E402
from app.sanitize import MAX_HTML_BYTES  # noqa: E402
from app.server import make_servers  # noqa: E402
from test_viewer import get  # noqa: E402


class FakeProvider:
    """Serves whatever is in ENTRIES; validates paths like the real provider."""
    ENTRIES = {
        "page": ("text/html", b'<p onclick="x()">hi<script>alert(1)<\/script>'
                              b'<link rel="dns-prefetch" href="//evil.example"></p>'),
        "big": ("text/html", b"<p>" + b"a" * (MAX_HTML_BYTES + 1)),
        "style.css": ("text/css", b"@import 'https://evil.example/x.css'; p{background:url(//evil.example/y)}"),
        "bigcss": ("text/css", b"p{}" * (1024 * 1024)),
        "font.woff2": ("font/woff2", b"x"),
        "blob": ("application/octet-stream", b"x"),
        "pic.png": ("image/png", b"\x89PNG"),
    }

    def get_entry(self, book, path):
        check_path(path)
        if path not in self.ENTRIES:
            raise EntryNotFound(path)
        mime, data = self.ENTRIES[path]
        return Entry(path, mime, data)


class ContentPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shell, cls.content = make_servers(FakeProvider())
        threading.Thread(target=cls.content.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.content.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.content.shutdown()
        cls.content.server_close()
        cls.shell.server_close()

    def test_html_is_sanitised_before_serving(self):
        s, h, body = get(self.url, "/a/b/page")
        self.assertEqual(s, 200)
        self.assertEqual(h["content-type"], "text/html; charset=utf-8")
        for bad in (b"<script", b"onclick", b"dns-prefetch", b"evil.example"):
            self.assertNotIn(bad, body)
        self.assertIn(b"hi", body)

    def test_css_is_sanitised_before_serving(self):
        s, _, body = get(self.url, "/a/b/style.css")
        self.assertEqual(s, 200)
        self.assertNotIn(b"evil.example", body)
        self.assertNotIn(b"@import", body)

    def test_strict_headers(self):
        _, h, _ = get(self.url, "/a/b/page")
        csp = h["content-security-policy"]
        for d in ("default-src 'none'", "script-src 'none'", "connect-src 'none'", "font-src 'none'",
                  "object-src 'none'", "frame-src 'none'", "form-action 'none'", "base-uri 'none'", "sandbox",
                  f"frame-ancestors http://127.0.0.1:{self.shell.server_port}"):
            self.assertIn(d, csp)
        self.assertEqual(h["x-content-type-options"], "nosniff")
        self.assertEqual(h["referrer-policy"], "no-referrer")
        self.assertEqual(h["x-dns-prefetch-control"], "off")
        self.assertIn("camera=()", h["permissions-policy"])
        self.assertEqual(h["cross-origin-opener-policy"], "same-origin")
        # error pages carry the same policy
        _, h404, _ = get(self.url, "/a/b/missing")
        self.assertEqual(h404["content-security-policy"], csp)

    def test_mime_allowlist(self):
        for path in ("font.woff2", "blob"):
            self.assertEqual(get(self.url, f"/a/b/{path}")[0], 415, path)
        self.assertEqual(get(self.url, "/a/b/pic.png")[0], 200)

    def test_size_limits(self):
        s, _, body = get(self.url, "/a/b/big")
        self.assertEqual(s, 413)
        self.assertIn(b"byte limit", body)
        self.assertEqual(get(self.url, "/a/b/bigcss")[0], 413)

    def test_encoded_and_traversal_paths_rejected(self):
        for path in ("..%2fpage", "%2e%2e/page", "a/%2e%2e/page", "%252e%252e/page", "a%252fpage",
                     "a%255cpage", "%5cpage", "a%00b", "%2e/page", "page%2500"):
            self.assertEqual(get(self.url, f"/a/b/{path}")[0], 400, path)


class RealArchive(unittest.TestCase):
    """The same checks through kiwix-serve and the synthetic fixture."""

    @classmethod
    def setUpClass(cls):
        cls.stack = Stack(fixture_zim())

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()

    def test_malicious_fixture_is_served_inert(self):
        s, _, body = get(self.stack.content_url, f"/a/{BOOK}/malicious")
        self.assertEqual(s, 200)
        for bad in (b"<script", b"onerror", b"onload", b"onmouseover", b"<base", b"<form", b"<iframe", b"<svg",
                    b"preconnect", b"prefetch", b"preload", b"dns-prefetch", b"target=", b"https://evil.example/pixel"):
            self.assertNotIn(bad, body, bad)
        self.assertIn(b'src="diagram.png"', body)

    def test_traversal_links_stay_on_the_content_origin_and_404(self):
        for path in ("/etc/passwd", f"/a/{BOOK}/../../etc/passwd"):  # a browser normalises the second to the first
            self.assertIn(get(self.stack.content_url, path)[0], (400, 404), path)
        self.assertEqual(get(self.stack.content_url, f"/a/{BOOK}/%252e%252e/index")[0], 400)
        self.assertEqual(get(self.stack.shell_url, f"/read/{BOOK}/{urllib.parse.quote('%2e%2e')}/x")[0], 400)


if __name__ == "__main__":
    unittest.main()
