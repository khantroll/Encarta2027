"""E07 in Chromium: the hostile fixture page executes nothing and starts no outbound request, even an attempt,
and the decision on script-dependent archives is pinned by the "collapsible" fixture page.

Needs: pip install playwright && playwright install chromium   (CI does this during setup)
"""
import os
import unittest

from playwright.sync_api import sync_playwright

from support import BOOK, Stack, fixture_zim


class Isolation(unittest.TestCase):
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
        self.attempted, self.escaped, self.dialogs = [], [], []
        self.page.on("request", lambda r: self.attempted.append(r.url))
        self.page.on("dialog", lambda d: (self.dialogs.append(d.message), d.dismiss()))
        self.page.route(lambda u: not u.startswith("http://127.0.0.1"),
                        lambda r: (self.escaped.append(r.request.url), r.abort()))

    def tearDown(self):
        self.page.close()

    def open(self, path):
        self.page.goto(f"{self.stack.shell_url}/read/{BOOK}/{path}")
        self.page.wait_for_selector("#article")
        frame = next(f for f in self.page.frames if f != self.page.main_frame)
        frame.wait_for_load_state()
        return frame

    def test_hostile_page_is_inert(self):
        frame = self.open("malicious")
        frame.hover("#hover")                  # inline onmouseover would set the title
        frame.click("#top-nav", timeout=2000)  # remote link with target=_top: now plain text
        frame.click("#tab-js", timeout=2000)   # obfuscated javascript: URL: now plain text
        self.page.wait_for_timeout(500)        # time for a meta refresh or late handler
        self.assertEqual(frame.title(), "Malicious Test Page")
        self.assertEqual(self.dialogs, [])
        self.assertTrue(self.page.url.startswith(self.stack.shell_url), "top-level page navigated away")
        self.assertTrue(frame.url.startswith(self.stack.content_url + "/a/"), frame.url)
        # Not just blocked: the sanitiser removed every remote reference, so nothing is even attempted.
        self.assertEqual([u for u in self.attempted if not u.startswith("http://127.0.0.1")], [])
        self.assertEqual(self.escaped, [])
        dom = frame.evaluate("""() => ({
            links: [...document.querySelectorAll('link')].map(l => l.rel + ' ' + l.getAttribute('href')),
            base: document.querySelectorAll('base').length,
            handlers: [...document.querySelectorAll('*')].flatMap(e => [...e.attributes].map(a => a.name))
                      .filter(n => n.startsWith('on')),
            forms: document.querySelectorAll('form,input,button,iframe,object,embed,svg,script').length,
            img: document.getElementById('handler-img').currentSrc,
            noscript: document.getElementById('noscript').textContent,
        })""")
        self.assertEqual(dom["links"], ["stylesheet style.css"])
        self.assertEqual((dom["base"], dom["handlers"], dom["forms"]), (0, [], 0))
        self.assertTrue(dom["img"].startswith(self.stack.content_url), "relative URLs must resolve on the content origin")
        self.assertEqual(dom["noscript"], "Scripts are off.")

    def test_dot_dot_paths_stay_on_the_content_origin(self):
        frame = self.open("malicious")
        frame.click("#traversal")
        frame.wait_for_url(self.stack.content_url + "/etc/passwd")
        self.assertIn("Not found", frame.inner_text("body"))
        self.assertEqual(self.escaped, [])

    def test_script_dependent_section_stays_hidden_details_still_work(self):
        frame = self.open("collapsible")
        frame.click("#toggle")
        self.page.wait_for_timeout(300)
        # Decision (docs/THREAT_MODEL.md): archive scripts never run, so this section stays closed.
        self.assertFalse(frame.is_visible("#hidden-text"))
        # The script-free pattern works: the browser opens <details> itself.
        self.assertFalse(frame.is_visible("#native-text"))
        frame.click("#native summary")
        self.assertTrue(frame.is_visible("#native-text"))


if __name__ == "__main__":
    unittest.main()
