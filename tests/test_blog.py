"""Checks for the blog's HTML sanitiser and table of contents.   python3 -m unittest discover tests"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import blog


class Sanitiser(unittest.TestCase):
    def test_removes_scripts_handlers_and_embeds(self):
        out = blog.render_content(
            '<p onclick="x()" style="color:red" class="c">Hi <script>alert(1)</script>there</p>'
            '<style>p{display:none}</style><iframe src="https://evil.example"><p>inside</p></iframe>'
            '<img src=x onerror=alert(1)><svg><script>alert(2)</script></svg><form><input name=a><button>Go</button></form>'
            '<object data="x"></object><embed src="x"><p>after</p>')
        self.assertEqual(out, "<p>Hi there</p><p>after</p>")

    def test_unsafe_links_become_text(self):
        for bad in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", " java\tscript:alert(1)", "&#106;avascript:alert(1)",
                    "data:text/html,<script>alert(1)</script>", "vbscript:x"):
            out = blog.render_content(f'<p><a href="{bad}">click</a></p>')
            self.assertEqual(out, "<p>click</p>", bad)

    def test_safe_links_are_kept(self):
        out = blog.render_content('<p><a href="https://example.org/a?b=1&amp;c=2" target="_blank" onclick="x()">out</a> '
                                  '<a href="/support">in</a> <a href="#part">jump</a> <a href="mailto:a@b.co">mail</a></p>')
        self.assertEqual(out, '<p><a href="https://example.org/a?b=1&amp;c=2" rel="noopener">out</a> '
                              '<a href="/support">in</a> <a href="#part">jump</a> <a href="mailto:a@b.co">mail</a></p>')

    def test_text_is_escaped_and_attributes_cannot_break_out(self):
        out = blog.render_content('<p>1 &lt; 2 &amp; 3 &gt; 2 <b>&lt;script&gt;</b></p><h2 id=\'a"><script>\'>T</h2>')
        self.assertIn("<p>1 &lt; 2 &amp; 3 &gt; 2 <b>&lt;script&gt;</b></p>", out)
        self.assertNotIn("<script", out)
        self.assertIn('<h2 id="a&quot;&gt;&lt;script&gt;">T</h2>', out)

    def test_unclosed_and_misnested_markup_is_balanced(self):
        self.assertEqual(blog.render_content("<p>one<p>two<ul><li>a<li>b</ul><strong>bold"),
                         "<p>one</p><p>two</p><ul><li>a</li><li>b</li></ul><strong>bold</strong>")
        self.assertEqual(blog.render_content("</div></p><em>x</strong></em>"), "<em>x</em>")

    def test_wrappers_are_unwrapped_and_tables_scroll(self):
        out = blog.render_content('<div class="w"><section><table><tr><td colspan="2" style="x">a</td></tr></table></section></div>')
        self.assertEqual(out, '<div class="table-scroll" role="region" aria-label="Table" tabindex="0">'
                              '<table><tr><td colspan="2">a</td></tr></table></div>')

    def test_page_title_stays_the_only_h1(self):
        out = blog.render_content("<h1>My  Title</h1><p>x</p><h1>Other</h1>", "my title")
        self.assertEqual(out, "<p>x</p><h2>Other</h2>")


class TableOfContents(unittest.TestCase):
    BODY = ('<p>Intro.</p><h2 id="one">First <em>part</em></h2><p>a</p><h2>No id</h2><h3 id="sub">Sub</h3>'
            '<h2 id="Two_B">Second</h2><h2 id="faq">FAQ</h2><h3>Q?</h3><p>A.</p>')
    TOC = ('<nav class="post-toc" aria-labelledby="rr-toc"><h2 id="rr-toc">Table of contents</h2><ol>'
           '<li><a href="#one">First part</a></li><li><a href="#Two_B">Second</a></li></ol></nav>')

    def test_after_key_takeaways(self):
        out = blog.render_content("<h2>Key takeaways</h2><ul><li>x</li><li>y</li></ul>" + self.BODY)
        self.assertTrue(out.startswith('<section class="takeaways"><h2>Key takeaways</h2><ul><li>x</li><li>y</li></ul></section>'
                                       + self.TOC + "<p>Intro.</p>"), out)

    def test_above_the_content_when_there_are_no_takeaways(self):
        out = blog.render_content(self.BODY)
        self.assertTrue(out.startswith(self.TOC + "<p>Intro.</p>"), out)
        self.assertNotIn("takeaways", out)

    def test_ids_are_never_renamed_and_faq_is_left_out(self):
        out = blog.render_content(self.BODY)
        self.assertIn('<h2 id="Two_B">Second</h2>', out)
        self.assertIn('<h2 id="faq">FAQ</h2>', out)
        self.assertNotIn('href="#faq"', out)
        self.assertNotIn('href="#sub"', out)

    def test_left_out_when_no_heading_qualifies(self):
        out = blog.render_content("<h2>Key takeaways</h2><ul><li>x</li></ul><h2>Plain</h2><p>a</p><h2 id='faq'>FAQ</h2>")
        self.assertNotIn("post-toc", out)
        self.assertIn('<section class="takeaways">', out)

    def test_takeaways_in_another_language(self):
        out = blog.render_content('<h2>Points clés</h2><ul><li>x</li></ul><h2 id="a">A</h2>')
        self.assertTrue(out.startswith('<section class="takeaways"><h2>Points clés</h2><ul><li>x</li></ul></section><nav'), out)

    def test_first_heading_without_a_list_is_not_takeaways(self):
        out = blog.render_content('<h2>Overview</h2><p>Text.</p><h2 id="a">A</h2><ul><li>x</li></ul>')
        self.assertTrue(out.startswith('<nav class="post-toc"'), out)
        self.assertNotIn("takeaways", out)


class Details(unittest.TestCase):
    def test_json_ld(self):
        s = blog.jsonld_script({"jsonLd": {"@type": "BlogPosting", "headline": "</script><script>x"}}, "https://x/blog/a")
        self.assertEqual(s.count("</script>"), 1)
        self.assertIn('"url":"https://x/blog/a"', s)
        self.assertIn('"mainEntityOfPage":"https://x/blog/a"', s)
        self.assertEqual(blog.jsonld_script({"jsonLd": {}}, "u"), "")
        self.assertEqual(blog.jsonld_script({}, "u"), "")
        self.assertNotIn("mainEntityOfPage", blog.jsonld_script({"jsonLd": {"url": "https://x/own"}}, "u"))

    def test_language_and_direction(self):
        self.assertEqual(blog.lang_attrs({"language": "en"}), "")
        self.assertEqual(blog.lang_attrs({"language": "en-GB"}), "")
        self.assertEqual(blog.lang_attrs({"language": "fr"}), ' lang="fr"')
        self.assertEqual(blog.lang_attrs({"language": "ar"}), ' lang="ar" dir="rtl"')
        self.assertEqual(blog.lang_attrs({"language": '"><script>'}), "")
        self.assertEqual(blog.lang_attrs({}), "")

    def test_date_and_read_time(self):
        self.assertEqual(blog.meta_line({"published": "2026-10-14", "read_time": 6}),
                         '<time datetime="2026-10-14">October 14, 2026</time> <span aria-hidden="true">·</span> 6 min read')
        self.assertEqual(blog.meta_line({"published_at": "2026-10-14T08:00:00Z"}), '<time datetime="2026-10-14">October 14, 2026</time>')
        self.assertEqual(blog.meta_line({"published": "soon", "read_time": "long"}), "")


if __name__ == "__main__":
    unittest.main()
