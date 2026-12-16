"""E08 in Chromium: keyboard-only flow home -> subject -> article -> related place/event, focus visible,
reduced motion, narrow layout, and no request leaves the machine."""
import os
import unittest

from playwright.sync_api import sync_playwright

from support import Stack, fixture_zim


class DiscoveryBrowser(unittest.TestCase):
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
        self.escaped = []
        self.context = self.browser.new_context(viewport={"width": 1280, "height": 860})
        self.context.route(lambda u: not u.startswith("http://127.0.0.1"),
                           lambda r: (self.escaped.append(r.request.url), r.abort()))
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.escaped, [], "shell requested something outside loopback")

    def focus_link(self, name):
        for _ in range(80):
            self.page.keyboard.press("Tab")
            if self.page.evaluate("document.activeElement.textContent.trim()") == name:
                return
        self.fail(f"Tab never reached {name!r}")

    def test_keyboard_only_flow(self):
        p = self.page
        p.goto(self.stack.shell_url + "/")
        self.focus_link("Mock subject A")
        outline = p.evaluate("getComputedStyle(document.activeElement).outlineStyle")
        self.assertNotEqual(outline, "none", "focused link shows no focus outline")
        p.keyboard.press("Enter")
        p.wait_for_url("**/subjects/mock-subject-a")
        self.focus_link("Mock article A1")
        p.keyboard.press("Enter")
        p.wait_for_url("**/mock/article/mock-article-a1")
        self.focus_link("Mock place A1 (Atlas)")
        p.keyboard.press("Enter")
        p.wait_for_url("**/atlas/mock-place-a1")
        self.assertIn("Mock place A1", p.inner_text("main"))
        self.focus_link("Mock event A1 (Timeline)")
        p.keyboard.press("Enter")
        p.wait_for_url("**/timeline/mock-event-a1")
        self.assertEqual(p.inner_text('nav[aria-label=Primary] a[aria-current=page]'), "Timeline")
        # back/forward buttons
        p.click("#back")
        p.wait_for_url("**/atlas/mock-place-a1")
        p.click("#forward")
        p.wait_for_url("**/timeline/mock-event-a1")

    def test_skip_link_moves_focus_to_main(self):
        self.page.goto(self.stack.shell_url + "/subjects")
        self.page.keyboard.press("Tab")
        self.page.keyboard.press("Enter")
        self.assertTrue(self.page.url.endswith("#main"))

    def test_reduced_motion_disables_animation(self):
        ctx = self.browser.new_context(reduced_motion="reduce")
        pg = ctx.new_page()
        pg.goto(self.stack.shell_url + "/")
        pg.evaluate("document.body.insertAdjacentHTML('beforeend', '<div id=probe style=\"transition: all 1s; animation: x 1s\"></div>')")
        css = pg.evaluate("const s = getComputedStyle(document.getElementById('probe')); [s.transitionDuration, s.animationName]")
        self.assertEqual(css, ["0s", "none"])
        ctx.close()

    def test_narrow_layout_has_no_horizontal_scroll(self):
        self.page.set_viewport_size({"width": 400, "height": 800})
        for path in ["/", "/mock/article/mock-article-a1", "/atlas/mock-place-a1"]:
            self.page.goto(self.stack.shell_url + path)
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 400, path)

    def test_text_contrast_meets_aa(self):
        self.page.goto(self.stack.shell_url + "/")
        def lum(c):
            r, g, b = [int(x) / 255 for x in c]
            f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
        for sel in ["body", ".muted", "nav.primary a", ".mock", ".mock-banner", ".pack-state", "a"]:
            fg, bg = self.page.evaluate("""sel => { const el = document.querySelector(sel);
                const fg = getComputedStyle(el).color;
                let e = el, bg = 'rgba(0, 0, 0, 0)';
                while (e && (bg === 'rgba(0, 0, 0, 0)')) { bg = getComputedStyle(e).backgroundColor; e = e.parentElement; }
                return [fg, bg]; }""", sel)
            nums = lambda s: re.findall(r"[\d.]+", s)[:3]
            import re
            l1, l2 = sorted([lum(nums(fg)), lum(nums(bg))], reverse=True)
            self.assertGreaterEqual((l1 + 0.05) / (l2 + 0.05), 4.5, sel)


if __name__ == "__main__":
    unittest.main()
