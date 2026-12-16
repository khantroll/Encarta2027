"""E08 UI shell (issue #8): persistent nav, breadcrumbs, pack state, mock labelling, routes. HTTP only."""
import re
import unittest

from support import BOOK, Stack, fixture_zim
from test_viewer import get

NAV = ["Home", "Subjects", "Atlas", "Timeline", "Media", "Exhibits", "Adventure", "Library"]
PAGES = ["/", "/subjects", "/subjects/mock-subject-a", "/mock/article/mock-article-a1", "/atlas",
         "/atlas/mock-place-a1", "/timeline", "/timeline/mock-event-a1", "/media", "/exhibits",
         "/exhibits/mock-exhibit-a", "/adventure", "/library", "/wireframes",
         f"/read/{BOOK}/index", f"/search?q=orbit"]


class Discovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = Stack(fixture_zim())

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()

    def get(self, path):
        st, h, body = get(self.stack.shell_url, path)
        return st, h, body.decode()

    def test_every_page_has_persistent_nav_search_history_and_pack_state(self):
        for path in PAGES:
            with self.subTest(path=path):
                st, h, body = self.get(path)
                self.assertEqual(st, 200)
                nav = re.search(r'<nav aria-label="Primary".*?</nav>', body, re.S).group(0)
                labels = re.findall(r">([A-Za-z]+)</a>", nav)
                self.assertEqual(labels, NAV)
                self.assertIn('role="search"', body)
                self.assertIn('id="back"', body)
                self.assertIn('id="forward"', body)
                self.assertIn("Offline · 1 archive installed", body)
                self.assertIn('href="#main"', body)  # skip link
                self.assertIn("script-src 'self'", h["content-security-policy"])
                self.assertNotIn("unsafe-inline", h["content-security-policy"])

    def test_current_section_is_marked(self):
        for path, label in [("/", "Home"), ("/subjects/mock-subject-a", "Subjects"),
                            ("/mock/article/mock-article-a1", "Subjects"), ("/atlas/mock-place-a1", "Atlas"),
                            ("/timeline", "Timeline"), ("/media", "Media"), ("/exhibits", "Exhibits"),
                            ("/adventure", "Adventure"), ("/library", "Library"),
                            (f"/read/{BOOK}/index", "Library")]:
            with self.subTest(path=path):
                _, _, body = self.get(path)
                marked = re.findall(r'<a href="[^"]*" aria-current="page">([A-Za-z]+)</a>', body)
                self.assertEqual(marked, [label])

    def test_breadcrumbs(self):
        _, _, body = self.get("/mock/article/mock-article-a1")
        crumbs = re.search(r'<nav aria-label="Breadcrumb".*?</nav>', body, re.S).group(0)
        self.assertEqual(re.findall(r">([^<>]+)</(?:a|span)>", crumbs),
                         ["Home", "Subjects", "Mock subject A", "Mock article A1"])
        self.assertIn('href="/subjects/mock-subject-a"', crumbs)

    def test_flow_home_subject_article_place_and_event(self):
        _, _, home = self.get("/")
        self.assertIn('href="/subjects/mock-subject-a"', home)
        _, _, subj = self.get("/subjects/mock-subject-a")
        self.assertIn('href="/mock/article/mock-article-a1"', subj)
        _, _, art = self.get("/mock/article/mock-article-a1")
        self.assertIn('href="/atlas/mock-place-a1"', art)
        self.assertIn('href="/timeline/mock-event-a1"', art)
        _, _, place = self.get("/atlas/mock-place-a1")
        self.assertIn('href="/mock/article/mock-article-a1"', place)
        self.assertIn('href="/timeline/mock-event-a1"', place)
        _, _, event = self.get("/timeline/mock-event-a1")
        self.assertIn('href="/atlas/mock-place-a1"', event)

    def test_every_mock_item_is_labelled(self):
        # Each list item or card title that names a mock item carries a MOCK badge.
        for path in PAGES:
            if path.startswith(("/read", "/search", "/library", "/wireframes")):
                continue
            with self.subTest(path=path):
                _, _, body = self.get(path)
                main = body[body.index('<main'):]
                self.assertIn("Mock data.", main)
                for li in re.findall(r"<li[^>]*>(.*?)</li>", main, re.S):
                    if "Mock " in re.sub(r"<[^>]+>", "", li) and "<a " in li:
                        self.assertIn('class="mock"', li, li)
                for h in re.findall(r"<h[13][^>]*>(.*?)</h[13]>", main, re.S):
                    if "(mock)" in h or h.startswith("Mock "):
                        self.assertIn('class="mock"', h, h)

    def test_empty_article_modules_are_hidden(self):
        _, _, a2 = self.get("/mock/article/mock-article-a2")
        self.assertNotIn("Media strip", a2)
        self.assertNotIn("Contextual facts", a2)
        self.assertNotIn("/atlas/", a2)
        self.assertIn("/timeline/mock-event-a2", a2)

    def test_unknown_pages_404(self):
        for path in ["/subjects/nope", "/mock/article/nope", "/atlas/nope", "/timeline/nope",
                     "/exhibits/nope", "/media/x", "/mock/x", "/nope", "/wireframes/nope.svg",
                     "/wireframes/..%2f..%2fapp%2fserver.py"]:
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)

    def test_wireframes_served_and_gate_b_open(self):
        _, _, idx = self.get("/wireframes")
        self.assertIn("not approved yet", idx)
        for n in ["home", "subject", "article", "atlas", "timeline", "media", "exhibit", "adventure"]:
            st, h, body = self.get(f"/wireframes/{n}.svg")
            self.assertEqual(st, 200)
            self.assertTrue(h["content-type"].startswith("image/svg+xml"))
            self.assertIn("<svg", body)
            self.assertNotIn("<script", body)
            self.assertIn("MOCK", body)

    def test_library_lists_installed_archives(self):
        _, _, body = self.get("/library")
        self.assertIn("Synthetic Orbit Fixture", body)
        _, _, home = self.get("/")
        self.assertIn("Synthetic Orbit Fixture", home)  # home still links installed archives

    def test_archive_article_still_isolated(self):
        _, _, body = self.get(f"/read/{BOOK}/index")
        self.assertIn('sandbox=""', body)
        self.assertIn(f":{self.stack.content.server_port}/a/{BOOK}/index", body)


if __name__ == "__main__":
    unittest.main()
