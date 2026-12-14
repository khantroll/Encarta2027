"""E03 acceptance on the synthetic fixture: provider, origin isolation, headers, error handling."""
import http.client
import unittest
import urllib.parse

from support import BOOK, Stack, fixture_zim  # noqa: E402  (tests/ is on sys.path when run as a script dir)
from app.provider import EntryNotFound, InvalidRequest, Entry  # noqa: E402
from app.server import make_servers  # noqa: E402

NON_ASCII = "Zürich_Überflug"


def get(base, path, host=None, method="GET"):
    h, p = base.removeprefix("http://").split(":")
    c = http.client.HTTPConnection(h, int(p), timeout=10)
    c.request(method, path, headers={"Host": host} if host else {})
    r = c.getresponse()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = Stack(fixture_zim())
        cls.p = cls.stack.provider

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()


class ProviderTests(Base):
    def test_archives_metadata_capabilities(self):
        [a] = self.p.list_archives()
        self.assertEqual((a.name, a.title, a.language, a.has_fulltext_index),
                         (BOOK, "Synthetic Orbit Fixture", "eng", True))
        self.assertEqual(self.p.metadata(BOOK, "Creator"), "Encarta2027")
        self.assertTrue(self.p.capabilities(BOOK).fulltext_search)
        self.assertEqual(self.p.main_path(BOOK), "index")

    def test_entries(self):
        e = self.p.get_entry(BOOK, "index")
        self.assertEqual((e.path, e.mime), ("index", "text/html"))
        self.assertIn(b"Orbit Primer", e.data)
        self.assertEqual(self.p.get_entry(BOOK, "diagram.png").mime, "image/png")
        self.assertEqual(self.p.get_entry(BOOK, "style.css").mime, "text/css")
        self.assertEqual(self.p.get_entry(BOOK, NON_ASCII).path, NON_ASCII)

    def test_redirect_is_resolved_to_canonical_path(self):
        e = self.p.get_entry(BOOK, "sputnik")
        self.assertEqual(e.path, "satellite")
        self.assertIn(b"Satellite", e.data)

    def test_missing_and_invalid(self):
        with self.assertRaises(EntryNotFound):
            self.p.get_entry(BOOK, "nope")
        for bad in ("../x", "a/../b", "/abs", "a\\b", "a\x00b", ""):
            with self.assertRaises(InvalidRequest, msg=repr(bad)):
                self.p.get_entry(BOOK, bad)
        for bad_book in ("bad/name", "..", ".", ".hidden", "abc\n", ""):
            with self.assertRaises(InvalidRequest, msg=repr(bad_book)):
                self.p.get_entry(bad_book, "index")


class ViewerTests(Base):
    def test_home_lists_archive_and_links_to_main_page(self):
        s, h, body = get(self.stack.shell_url, "/")
        self.assertEqual(s, 200)
        self.assertIn(f'href="/read/{BOOK}/index"'.encode(), body)

    def test_article_is_framed_from_a_different_origin_in_a_strict_sandbox(self):
        s, h, body = get(self.stack.shell_url, f"/read/{BOOK}/index")
        self.assertEqual(s, 200)
        self.assertIn(b'sandbox=""', body)  # empty token list: no scripts, forms, popups, top navigation
        self.assertIn(f'src="{self.stack.content_url}/a/{BOOK}/index"'.encode(), body)
        self.assertNotEqual(self.stack.shell_url, self.stack.content_url)
        self.assertNotIn(b"Orbit Primer", body, "archive HTML must not appear in the shell origin")
        self.assertIn("frame-src " + self.stack.content_url, h["content-security-policy"])

    def test_content_origin_headers(self):
        s, h, body = get(self.stack.content_url, f"/a/{BOOK}/malicious")
        self.assertEqual(s, 200)
        csp = h["content-security-policy"]
        for needle in ("default-src 'none'", "sandbox", "img-src 'self'", "form-action 'none'", "frame-ancestors " + self.stack.shell_url):
            self.assertIn(needle, csp)
        self.assertNotIn("script-src", csp)  # falls back to default-src 'none'
        self.assertEqual(h["x-content-type-options"], "nosniff")
        self.assertIn(b"<script>", body, "bytes are served verbatim; the browser is what blocks them")

    def test_content_types_and_assets(self):
        for path, ctype in [("index", "text/html"), ("style.css", "text/css"), ("diagram.png", "image/png")]:
            s, h, _ = get(self.stack.content_url, f"/a/{BOOK}/{path}")
            self.assertEqual((s, h["content-type"].split(";")[0]), (200, ctype), path)
        s, _, body = get(self.stack.content_url, f"/a/{BOOK}/{urllib.parse.quote(NON_ASCII)}")
        self.assertEqual(s, 200)
        self.assertIn("Überflug".encode(), body)

    def test_redirects(self):
        s, h, _ = get(self.stack.shell_url, f"/read/{BOOK}/sputnik")
        self.assertEqual((s, h["location"]), (302, f"/read/{BOOK}/satellite"))
        s, h, _ = get(self.stack.content_url, f"/a/{BOOK}/sputnik")
        self.assertEqual((s, h["location"]), (302, f"/a/{BOOK}/satellite"))

    def test_missing_entry_shows_a_clear_error(self):
        s, _, body = get(self.stack.shell_url, f"/read/{BOOK}/nope")
        self.assertEqual(s, 404)
        self.assertIn(b"Entry not found", body)
        self.assertNotIn(b"<iframe", body)
        s, _, body = get(self.stack.content_url, f"/a/{BOOK}/nope")
        self.assertEqual(s, 404)

    def test_path_traversal_and_bad_input_rejected(self):
        for path in (f"/a/{BOOK}/..%2f..%2fetc%2fpasswd", f"/a/{BOOK}/%2e%2e/x", "/a/bad%2fbook/index"):
            s, _, _ = get(self.stack.content_url, path)
            self.assertIn(s, (400, 404), path)
        s, _, _ = get(self.stack.shell_url, f"/read/{BOOK}/..%2fsecret")
        self.assertEqual(s, 400)

    def test_dns_rebinding_and_methods(self):
        self.assertEqual(get(self.stack.shell_url, "/", host="evil.example")[0], 421)
        port = self.stack.shell.server_port
        self.assertEqual(get(self.stack.shell_url, "/", host=f"localhost:{port}")[0], 421)  # origins are pinned to 127.0.0.1
        self.assertEqual(get(self.stack.content_url, f"/a/{BOOK}/index", host="evil.example")[0], 421)
        self.assertEqual(get(self.stack.shell_url, "/", method="POST")[0], 405)

    def test_servers_bind_loopback_only(self):
        for srv in (self.stack.shell, self.stack.content):
            self.assertEqual(srv.server_address[0], "127.0.0.1")


class FakeProvider:
    def get_entry(self, book, path):
        return Entry(path, "application/x-shockwave-flash", b"x")


class MimePolicy(unittest.TestCase):
    def test_unlisted_mime_refused(self):
        shell, content = make_servers(FakeProvider())
        import threading
        threading.Thread(target=content.serve_forever, daemon=True).start()
        try:
            s, _, _ = get(f"http://127.0.0.1:{content.server_port}", "/a/b/x")
            self.assertEqual(s, 415)
        finally:
            content.shutdown(); content.server_close(); shell.server_close()


if __name__ == "__main__":
    unittest.main()
