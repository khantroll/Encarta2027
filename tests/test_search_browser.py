"""E04 in Chromium: suggestions while typing, Enter opens the top hit, URL routing across reload and back/forward."""
import os
import unittest

from playwright.sync_api import sync_playwright

from support import BOOK, Stack, fixture_zim, noindex_zim


class SearchBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = Stack(fixture_zim(), noindex_zim())
        cls.pw = sync_playwright().start()
        exe = os.environ.get("PW_CHROMIUM")
        cls.browser = cls.pw.chromium.launch(executable_path=exe) if exe else cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.stack.close()

    def setUp(self):
        self.page = self.browser.new_page()
        self.url = self.stack.shell_url

    def tearDown(self):
        self.page.close()

    def type_query(self, text):
        self.page.select_option("#book", BOOK)
        self.page.fill("#q", "")
        self.page.type("#q", text, delay=20)

    def test_suggestions_appear_while_typing_and_enter_opens_top_hit(self):
        self.page.goto(f"{self.url}/")
        self.type_query("sat")
        self.page.wait_for_selector("#suggestions li")
        self.assertEqual(self.page.inner_text("#suggestions li:first-child"), "Satellite")
        self.assertEqual(self.page.get_attribute("#q", "aria-expanded"), "true")
        self.page.keyboard.press("Enter")
        self.page.wait_for_url(f"{self.url}/read/{BOOK}/satellite")
        self.page.wait_for_selector("#article")

    def test_unicode_suggestion_opens_non_ascii_article(self):
        self.page.goto(f"{self.url}/")
        self.type_query("zü")
        self.page.wait_for_selector("#suggestions li")
        self.page.keyboard.press("Enter")
        self.page.wait_for_url("**/read/" + BOOK + "/Z%C3%BCrich_%C3%9Cberflug")
        frame = next(f for f in self.page.frames if f != self.page.main_frame)
        frame.wait_for_selector("text=Ein Überflug")

    def test_arrow_to_all_results_then_enter_opens_results_page(self):
        self.page.goto(f"{self.url}/")
        self.type_query("orbit")
        self.page.wait_for_selector("#suggestions li")
        count = self.page.locator("#suggestions li").count()
        for _ in range(count):  # last item is "All results"
            self.page.keyboard.press("ArrowDown")
        self.assertIn("All results", self.page.inner_text("#suggestions li[aria-selected=true]"))
        self.page.keyboard.press("Enter")
        self.page.wait_for_url("**/search?book=" + BOOK + "&q=orbit")
        self.assertEqual(self.page.locator("ol.results li").count(), 4)

    def test_no_suggestion_submits_to_results_page(self):
        self.page.goto(f"{self.url}/")
        self.type_query("zzzqqq")
        self.page.keyboard.press("Enter")
        self.page.wait_for_url("**/search?**q=zzzqqq")
        self.assertIn("No results", self.page.inner_text("main"))

    def test_search_url_survives_reload_and_back_forward(self):
        self.page.goto(f"{self.url}/search?book={BOOK}&q=orbit&n=2")
        self.assertEqual(self.page.locator("ol.results li").count(), 2)
        self.page.click("a[rel=next]")
        self.page.wait_for_url("**start=2")
        self.assertEqual(self.page.locator("ol.results li").count(), 2)
        self.page.reload()
        self.assertEqual(self.page.locator("ol.results li").count(), 2)
        self.assertIn("start=2", self.page.url)
        self.page.click("ol.results li a")
        self.page.wait_for_selector("#article")
        article_url = self.page.url
        self.page.go_back()
        self.page.wait_for_url("**start=2")
        self.page.go_back()
        self.page.wait_for_url(f"**/search?book={BOOK}&q=orbit&n=2")
        self.page.go_forward()
        self.page.go_forward()
        self.page.wait_for_url(article_url)
        self.page.reload()  # article route survives reload too
        self.page.wait_for_selector("#article")
        self.assertEqual(self.page.url, article_url)

    def test_title_only_notice_for_archive_without_fulltext_index(self):
        self.page.goto(f"{self.url}/search?book=synthetic-noindex&q=sat")
        self.assertIn("no full-text index", self.page.inner_text("[role=status].notice"))
        self.assertEqual(self.page.locator("ol.results li").count(), 1)

    def test_hostile_titles_are_not_injected_as_html(self):
        self.page.goto(f"{self.url}/")
        self.type_query("giz")
        self.page.wait_for_selector("#suggestions li")
        self.assertEqual(self.page.inner_text("#suggestions li:first-child"), "Gizmo <img src=x onerror=alert(1)>&amp;")
        self.assertEqual(self.page.locator("#suggestions li *").count(), 0)
        self.page.goto(f"{self.url}/search?book={BOOK}&q=gizmo")
        self.assertEqual(self.page.locator("main img").count(), 0)
        self.assertIn("<img src=x", self.page.inner_text("ol.results li a"))

    def test_enter_right_after_typing_does_not_open_a_stale_hit(self):
        delayed = []

        def slow(route):
            delayed.append(route.request.url)
            self.page.wait_for_timeout(600)
            route.continue_()

        self.page.goto(f"{self.url}/")
        self.type_query("sat")
        self.page.wait_for_selector("#suggestions li")  # list for "sat" is open
        self.page.route("**/suggest?**", slow)
        self.page.type("#q", "x")  # now "satx": the open list is stale
        self.page.keyboard.press("Enter")
        self.page.wait_for_url("**/search?**q=satx")  # submitted the current text, did not open Satellite

    def test_enter_during_ime_composition_does_not_navigate(self):
        self.page.goto(f"{self.url}/")
        self.type_query("sat")
        self.page.wait_for_selector("#suggestions li")
        prevented = self.page.evaluate("""() => {
            const e = new KeyboardEvent('keydown', {key: 'Enter', isComposing: true, cancelable: true, bubbles: true});
            document.getElementById('q').dispatchEvent(e);
            return e.defaultPrevented;
        }""")
        self.assertFalse(prevented)
        self.assertEqual(self.page.url, f"{self.url}/")

    def test_search_box_defaults_to_the_archive_being_read(self):
        self.page.goto(f"{self.url}/read/synthetic-noindex/index")
        self.assertEqual(self.page.input_value("#book"), "synthetic-noindex")


if __name__ == "__main__":
    unittest.main()
