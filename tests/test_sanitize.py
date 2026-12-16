"""E07 sanitiser unit tests: hostile HTML/CSS in, inert same-origin HTML out. Standard library only."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from app.sanitize import safe_url, sanitize_css, sanitize_html  # noqa: E402


def clean(s: str) -> str:
    return sanitize_html(s.encode())[0].decode()


class Urls(unittest.TestCase):
    def test_relative_and_fragment_kept(self):
        for u in ("satellite", "./A/Foo", "../I/x.png", "/a/book/x", "#section", "Z%C3%BCrich", "Foo_(bar)?x=1"):
            self.assertEqual(safe_url(u), u, u)

    def test_anything_that_can_leave_the_origin_is_refused(self):
        for u in ("https://evil.example/", "http://x", "//evil.example/x", "/\\evil.example", "\\\\evil",
                  "javascript:alert(1)", "JaVaScRiPt:alert(1)", "java\tscript:x", "java\nscript:x",
                  " javascript:x", "\x01javascript:x", "&#106;avascript:x", "data:text/html,x", "vbscript:x",
                  "blob:x", "file:///etc/passwd", "ftp://x", "mailto:a@b", "Mission:Impossible", ""):
            self.assertIsNone(safe_url(u), repr(u))


class Html(unittest.TestCase):
    def assert_inert(self, out):
        low = out.lower()
        for bad in ("<script", " on", "javascript:", "<iframe", "<object", "<embed", "<form", "<input", "<base",
                    "<meta", "<svg", "evil.example/x", "<link rel=\"preconnect", "dns-prefetch", "srcdoc", "<!--"):
            if bad == " on":
                import re
                self.assertIsNone(re.search(r"<[^>]*\son[a-z]+\s*=", low), out)
            else:
                self.assertNotIn(bad, low, out)

    def test_scripts_handlers_and_active_content_removed(self):
        vectors = [
            "<script>alert(1)<\/script>", "<SCRIPT SRC=//evil.example/x.js><\/SCRIPT>",
            "<img src=x onerror=alert(1)>", "<body onload=alert(1)>", "<div ONMOUSEOVER='x'>a</div>",
            "<svg onload=alert(1)><script>alert(1)<\/script></svg>", "<iframe srcdoc='<script>x<\/script>'></iframe>",
            "<object data=x></object><embed src=x>", "<form action=//evil.example/x><input name=q></form>",
            "<base href=//evil.example/x>", "<meta http-equiv=refresh content='0;url=//evil.example/x'>",
            "<!-- <script>x<\/script> -->", "<a href='javascript:alert(1)'>x</a>",
            "<a href='&#106;&#97;vascript:alert(1)'>x</a>", "<a href=' java\tscript:x'>x</a>",
            "<template><script>x<\/script></template>", "<math><mi xlink:href='javascript:x'>x</mi></math>",
            "<img src=x:alert(1) onerror=x>", "<details open ontoggle=alert(1)>x</details>",
            "<a href=x onfocus=alert(1) autofocus>x</a>", "<style>@import 'https://evil.example/x';</style>",
            "<textarea><script>x<\/script></textarea>", "<noscript><img src=x onerror=alert(1)></noscript>",
            "<scr<script>ipt>alert(1)<\/script>", "<img src=\"x\" alt=\"\" \" onerror=alert(1)>",
        ]
        for v in vectors:
            self.assert_inert(clean(v))

    def test_connection_hints_removed_stylesheet_kept(self):
        out = clean('<link rel="dns-prefetch" href="//evil.example"><link rel=preconnect href=https://evil.example>'
                    '<link rel=prefetch href=a><link rel=preload href=a><link rel=prerender href=a>'
                    '<link rel=modulepreload href=a><link rel=icon href=a><link rel="stylesheet" href="style.css">'
                    '<link rel=stylesheet href=https://evil.example/x.css>')
        self.assertEqual(out.count("<link"), 1)
        self.assertIn('<link rel="stylesheet" href="style.css">', out)

    def test_remote_links_become_inert_text(self):
        out = clean('<a href="https://evil.example/x" target=_top ping=//evil.example rel=noopener>go</a>')
        self.assertNotIn("href", out)
        self.assertIn('class="external-link"', out)
        self.assertIn(">go</a>", out)
        self.assertNotIn("target", out)
        self.assertNotIn("ping", out)

    def test_remote_images_and_srcset_dropped_local_kept(self):
        out = clean('<img src=a.png srcset="b.png 2x, c.png 3x"><img src=//evil.example/x srcset="d.png 1x, https://e/x 2x">')
        self.assertIn('<img src="a.png" srcset="b.png 2x, c.png 3x">', out)
        self.assertIn("<img>", out)

    def test_text_and_attributes_are_re_escaped(self):
        out = clean('<p title="&quot;&gt;&lt;script&gt;">&lt;script&gt;alert(1)&lt;/script&gt; &amp; Ü</p>')
        self.assertIn('title="&quot;&gt;&lt;script&gt;"', out)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; Ü", out)

    def test_ordinary_article_markup_survives(self):
        src = ('<h2 id="h">History</h2><p class="lead">Text <b>bold</b> <a href="Other">link</a>'
               '<sup><a href="#cite-1">[1]</a></sup></p><table class="infobox"><tr><th scope="row">A</th>'
               '<td colspan="2">B</td></tr></table><figure><img src="../I/m.png" alt="m" width="10">'
               '<figcaption>cap</figcaption></figure><details><summary>More</summary>x</details>'
               '<math><mrow><mi>x</mi><mo>=</mo><mn>1</mn></mrow></math>')
        out = clean(src)
        for kept in ('<h2 id="h">History</h2>', '<a href="Other">link</a>', '<a href="#cite-1">[1]</a>',
                     '<th scope="row">A</th>', '<td colspan="2">B</td>', '<img src="../I/m.png" alt="m" width="10">',
                     "<details><summary>More</summary>x</details>", "<mi>x</mi>"):
            self.assertIn(kept, out)

    def test_output_is_well_nested_and_drop_elements_swallow_content(self):
        out = clean("<div><p>a<iframe><p>hidden</p></iframe>b<div>c")
        self.assertNotIn("hidden", out)
        self.assertTrue(out.endswith("</div></p></div>"), out)
        self.assertNotIn("rest", clean("<object>never closed <p>rest"))

    def test_bad_utf8_does_not_crash(self):
        out, _ = sanitize_html(b"<p>\xff\xfe ok</p>")
        self.assertIn(b"ok", out)


class Css(unittest.TestCase):
    def test_remote_urls_and_imports_removed(self):
        css = ("@import url(https://evil.example/a.css); @import 'b.css';"
               "a{background:url(https://evil.example/x.png)} b{background:url('//evil.example/y')}"
               "c{background:url(local.png)} d{background:u\\72l(https://evil.example/esc)}"
               "e{background:image-set('https://evil.example/s.png' 1x)} f{width:expression(alert(1))}"
               "@font-face{font-family:x;src:url(https://evil.example/f.woff)} g{behavior:url(x.htc)}"
               "h{background:url(javascript:alert(1))} i{content:'</style><script>'}")
        out = sanitize_css(css)
        self.assertNotIn("evil.example", out)
        self.assertNotIn("@import", out)
        self.assertNotIn("expression(", out)
        self.assertNotIn("image-set(", out)
        self.assertNotIn("javascript:", out)
        self.assertNotIn("</style", out)
        self.assertIn('url("local.png")', out)

    def test_style_attribute_and_element_are_sanitised(self):
        out = clean('<p style="background:url(https://evil.example/x)">a</p><style>p{background:url(//evil.example/y)}</style>')
        self.assertNotIn("evil.example", out)
        self.assertIn('style="background:none"', out)


if __name__ == "__main__":
    unittest.main()
