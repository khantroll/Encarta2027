"""E04 acceptance on the synthetic fixtures: provider search/suggest, results pages, notices, routing."""
import json
import unittest
import urllib.parse

from support import BOOK, Stack, fixture_zim, noindex_zim  # noqa: E402
from test_viewer import get  # noqa: E402

NOINDEX = "synthetic-noindex"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = Stack(fixture_zim(), noindex_zim())
        cls.p = cls.stack.provider

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()

    def search_page(self, q, book=BOOK, **extra):
        qs = urllib.parse.urlencode({"book": book, "q": q, **extra})
        return get(self.stack.shell_url, "/search?" + qs)


class ProviderSearch(Base):
    def test_structured_hits_and_paging(self):
        page = self.p.search(BOOK, "orbit", 0, 10)
        self.assertEqual(page.mode, "fulltext")
        self.assertEqual({h.path for h in page.hits}, {"index", "satellite", "malicious", "Zürich_Überflug"})
        top = next(h for h in page.hits if h.path == "index")
        self.assertEqual(top.title, "Orbit Primer")
        self.assertIn("orbit", top.snippet.lower())
        self.assertNotIn("<", top.snippet)  # plain text, not HTML
        first = self.p.search(BOOK, "orbit", 0, 2)
        second = self.p.search(BOOK, "orbit", 2, 2)
        self.assertEqual((len(first.hits), first.has_more, len(second.hits), second.has_more), (2, True, 2, False))
        self.assertFalse({h.path for h in first.hits} & {h.path for h in second.hits})

    def test_unicode_queries(self):
        self.assertIn("Zürich_Überflug", [h.path for h in self.p.search(BOOK, "Überflug").hits])
        self.assertIn("Zürich_Überflug", [h.path for h in self.p.search(BOOK, "zürich").hits])
        self.assertEqual(self.p.suggest(BOOK, "zü")[0].path, "Zürich_Überflug")

    def test_suggestions(self):
        s = self.p.suggest(BOOK, "sat")
        self.assertEqual((s[0].title, s[0].path), ("Satellite", "satellite"))
        self.assertEqual(self.p.suggest(BOOK, "zzzqqq"), [])

    def test_archive_without_fulltext_index_degrades_to_titles(self):
        self.assertFalse(self.p.capabilities(NOINDEX).fulltext_search)
        page = self.p.search(NOINDEX, "sat")
        self.assertEqual(page.mode, "title")
        self.assertEqual([h.path for h in page.hits], ["satellite"])

    def test_hostile_title_and_snippet_are_plain_text(self):
        [hit] = self.p.search(BOOK, "gizmo").hits
        self.assertEqual(hit.title, "Gizmo <img src=x onerror=alert(1)>&amp;")  # literal text, not markup
        self.assertIn("<b>markup</b>", hit.snippet)  # the archive's own text, still just text
        self.assertEqual(self.p.suggest(BOOK, "giz")[0].title, hit.title)

    def test_title_mode_paging_covers_every_title_once(self):
        everything = [s.path for s in self.p.suggest(NOINDEX, "s", 50)]
        self.assertGreaterEqual(len(everything), 2)
        seen, start = [], 0
        while True:
            page = self.p.search(NOINDEX, "s", start, 1)
            seen += [h.path for h in page.hits]
            if not page.has_more:
                break
            start += 1
            self.assertLess(start, 20)
        self.assertEqual(seen, everything)

    def test_bad_parameters(self):
        from app.provider import InvalidRequest
        for args in (("  ",), ("x", -1), ("x", 0, 0), ("x", 0, 101), ("x", 5001)):
            with self.assertRaises(InvalidRequest):
                self.p.search(BOOK, *args)


class SearchPages(Base):
    def test_results_page_links_to_articles(self):
        s, h, body = self.search_page("orbit")
        self.assertEqual(s, 200)
        text = body.decode()
        self.assertIn(f'href="/read/{BOOK}/index"', text)
        self.assertIn(f'href="/read/{BOOK}/Z%C3%BCrich_%C3%9Cberflug"', text)
        self.assertNotIn("full-text index", text)
        self.assertNotIn("<iframe", text)

    def test_pagination_links(self):
        _, _, body = self.search_page("orbit", n=2)
        self.assertIn('rel="next"', body.decode())
        self.assertNotIn('rel="prev"', body.decode())
        _, _, body = self.search_page("orbit", n=2, start=2)
        self.assertIn('rel="prev"', body.decode())
        self.assertNotIn('rel="next"', body.decode())

    def test_unicode_query_in_url(self):
        s, _, body = get(self.stack.shell_url, f"/search?book={BOOK}&q=%C3%9Cberflug")
        self.assertEqual(s, 200)
        self.assertIn("Zürich Überflug", body.decode())

    def test_no_results_and_empty_query(self):
        self.assertIn("No results", self.search_page("zzzqqq")[2].decode())
        self.assertEqual(self.search_page("")[0], 200)

    def test_notice_when_no_fulltext_index(self):
        s, _, body = self.search_page("sat", book=NOINDEX)
        self.assertEqual(s, 200)
        self.assertIn('role="status"', body.decode())
        self.assertIn("no full-text index", body.decode())
        self.assertIn(f'href="/read/{NOINDEX}/satellite"', body.decode())

    def test_query_is_escaped(self):
        evil = '"><script>alert(1)</script>'
        _, _, body = self.search_page(evil)
        text = body.decode()
        self.assertNotIn("<script>alert(1)</script>", text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)  # heading and <title>
        self.assertIn('value="&quot;&gt;&lt;script&gt;', text)  # search box

    def test_hostile_title_is_escaped_in_results_and_suggestions(self):
        _, _, body = self.search_page("gizmo")
        text = body.decode()
        self.assertNotIn("<img src=x", text)
        self.assertIn("Gizmo &lt;img src=x onerror=alert(1)&gt;&amp;amp;", text)
        self.assertIn("&lt;b&gt;markup&lt;/b&gt;", text)
        _, _, sug = get(self.stack.shell_url, f"/suggest?book={BOOK}&term=giz")
        self.assertEqual(json.loads(sug)[0]["title"], "Gizmo <img src=x onerror=alert(1)>&amp;")

    def test_start_is_capped(self):
        self.assertEqual(get(self.stack.shell_url, f"/search?book={BOOK}&q=a&start=5001")[0], 400)

    def test_suggest_endpoint(self):
        s, h, body = get(self.stack.shell_url, f"/suggest?book={BOOK}&term=sat")
        self.assertEqual((s, h["content-type"]), (200, "application/json"))
        self.assertEqual(json.loads(body)[0], {"title": "Satellite", "path": "satellite"})
        self.assertEqual(json.loads(get(self.stack.shell_url, f"/suggest?book={BOOK}&term=")[2]), [])
        self.assertEqual(get(self.stack.shell_url, "/search?book=../x&q=a")[0], 400)
        self.assertEqual(get(self.stack.shell_url, f"/search?book={BOOK}&q=a&start=-3")[0], 200)
        self.assertEqual(get(self.stack.shell_url, f"/search?book={BOOK}&q=a&start=x")[0], 400)


if __name__ == "__main__":
    unittest.main()
