"""E03 in a real browser (Chromium via Playwright): sandbox, no script execution, no remote requests,
relative links/images/CSS/redirects, back/forward and keyboard use.

Needs: pip install playwright && playwright install chromium   (CI does this during setup)
Set PW_CHROMIUM to use an existing Chromium binary.
"""
import os
import unittest

from playwright.sync_api import sync_playwright

from support import BOOK, Stack, fixture_zim


class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = Stack(fixture_zim())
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
        self.attempted, self.failed, self.escaped = [], {}, []
        self.page.on("request", lambda r: self.attempted.append(r.url))
        self.page.on("requestfailed", lambda r: self.failed.update({r.url: r.failure}))
        # A route only sees requests that got past CSP to the network layer. Abort them so the test
        # never really goes out, and record them as failures.
        self.page.route(lambda u: not u.startswith("http://127.0.0.1"),
                        lambda r: (self.escaped.append(r.request.url), r.abort()))

    def tearDown(self):
        self.page.close()

    def article_frame(self):
        self.page.wait_for_selector("#article")
        return next(f for f in self.page.frames if f != self.page.main_frame)

    def test_malicious_page_executes_nothing_and_requests_nothing_remote(self):
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/malicious")
        frame = self.article_frame()
        frame.wait_for_load_state()
        self.assertEqual(frame.title(), "Malicious Test Page")  # inline script would have set "pwned"
        self.assertEqual(self.escaped, [], "a remote request reached the network layer")
        # The browser still reports the attempt, but CSP stopped it before the network.
        self.assertEqual(self.failed.get("https://evil.example/pixel.png"), "csp")
        self.assertEqual(self.page.get_attribute("#article", "sandbox"), "")
        # The sandbox (not just the CSP) is in force: the frame has an opaque origin.
        self.assertEqual(frame.evaluate("window.origin"), "null")
        # Hostile vectors beyond subresources: meta refresh, remote link, form, iframe, @import, dns-prefetch.
        self.page.wait_for_timeout(500)  # let a meta refresh fire if it were going to
        self.assertTrue(frame.url.startswith(self.stack.content_url + "/a/"), frame.url)
        frame.click("button", timeout=2000)  # form submit: blocked by the sandbox (no allow-forms)
        self.page.wait_for_timeout(500)
        self.assertTrue(self.article_frame().url.startswith(self.stack.content_url + "/a/"), "form navigated away")
        frame.click("#remote", timeout=2000)  # remote link: blocked by the shell's frame-src
        self.page.wait_for_timeout(500)
        self.assertNotIn("evil.example", self.article_frame().url)
        self.assertEqual(self.escaped, [], "a remote request reached the network layer")

    def test_article_renders_with_image_css_and_content_origin(self):
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/index")
        frame = self.article_frame()
        frame.wait_for_load_state()
        self.assertTrue(frame.url.startswith(self.stack.content_url + "/a/"))
        self.assertEqual(frame.evaluate("getComputedStyle(document.body).backgroundColor"), "rgb(250, 246, 238)")
        self.assertGreater(frame.evaluate("document.images[0].naturalWidth"), 0)
        self.assertIn("Orbit Primer", frame.inner_text("h1"))

    def test_relative_links_non_ascii_and_redirect(self):
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/index")
        frame = self.article_frame()
        frame.click("text=Satellite")
        frame.wait_for_url(f"{self.stack.content_url}/a/{BOOK}/satellite")
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/index")
        self.article_frame().click("text=Zürich flyover")
        self.article_frame().wait_for_selector("text=Ein Überflug")
        # A redirect entry opened from the shell lands on the canonical URL.
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/sputnik")
        self.assertTrue(self.page.url.endswith(f"/read/{BOOK}/satellite"), self.page.url)

    def test_back_forward_after_following_an_article_link(self):
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/index")
        self.article_frame().click("text=Satellite")
        self.article_frame().wait_for_url(f"{self.stack.content_url}/a/{BOOK}/satellite")
        self.page.click("#back")
        self.article_frame().wait_for_url(f"{self.stack.content_url}/a/{BOOK}/index")
        self.page.click("#forward")
        self.article_frame().wait_for_url(f"{self.stack.content_url}/a/{BOOK}/satellite")

    def test_missing_entry_shows_error_page(self):
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/nope")
        self.assertIn("Entry not found", self.page.inner_text("[role=alert]"))
        self.assertEqual(self.page.locator("#article").count(), 0)

    def test_back_forward_home_and_keyboard(self):
        self.page.goto(f"{self.stack.shell_url}/")
        self.page.click("text=Synthetic Orbit Fixture")
        self.article_frame()
        self.assertTrue(self.page.url.endswith(f"/read/{BOOK}/index"))
        self.page.click("#back")
        self.page.wait_for_url(f"{self.stack.shell_url}/")
        self.page.click("#forward")
        self.page.wait_for_url(f"**/read/{BOOK}/index")
        # keyboard only: Tab reaches Home, then Back; Enter activates
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/index")
        self.page.keyboard.press("Tab")  # skip link
        self.page.keyboard.press("Tab")  # Home link
        self.assertEqual(self.page.evaluate("document.activeElement.textContent"), "Home")
        self.page.keyboard.press("Tab")  # Back button
        self.assertEqual(self.page.evaluate("document.activeElement.id"), "back")
        self.page.keyboard.press("Tab")  # Forward button
        self.assertEqual(self.page.evaluate("document.activeElement.id"), "forward")
        self.page.keyboard.press("Shift+Tab")
        self.page.keyboard.press("Shift+Tab")
        self.page.keyboard.press("Enter")  # Home
        self.page.wait_for_url(f"{self.stack.shell_url}/")


if __name__ == "__main__":
    unittest.main()
