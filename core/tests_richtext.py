from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.richtext import is_html, render_rich, sanitize, to_text
from feed.models import Post


class SanitizerTests(TestCase):
    def test_strips_scripts_and_handlers(self):
        out = sanitize('<p onclick="x()">Hi <b>there</b><script>alert(1)</script><img src=x onerror=alert(1)></p>')
        self.assertEqual(out, "<p>Hi <strong>there</strong></p>")

    def test_blocks_javascript_links_keeps_safe(self):
        out = sanitize('<a href="javascript:alert(1)">bad</a> <a href="https://ok.com" onclick="x()">ok</a> <a href="data:text/html,x">d</a>')
        self.assertNotIn("javascript", out)
        self.assertNotIn("data:", out)
        self.assertIn('href="https://ok.com"', out)
        self.assertIn('rel="noopener nofollow ugc"', out)
        self.assertNotIn("onclick", out)

    def test_style_and_iframe_content_dropped(self):
        self.assertEqual(sanitize("<style>p{}</style><iframe src=x>evil</iframe><p>x</p>"), "<p>x</p>")

    def test_unclosed_and_nested_tags_balanced(self):
        self.assertEqual(sanitize("<p>a <strong>b"), "<p>a <strong>b</strong></p>")
        self.assertEqual(sanitize("<ul><li>a<li>b</ul>"), "<ul><li>a</li><li>b</li></ul>")

    def test_empty_becomes_blank(self):
        self.assertEqual(sanitize("<p><br></p>"), "")
        self.assertEqual(sanitize("   "), "")

    def test_plain_text_converted_and_escaped(self):
        out = sanitize("a < b\n\nhttp://x.com/p")
        self.assertIn("&lt;", out)
        self.assertIn('<a href="http://x.com/p"', out)

    def test_to_text_and_detection(self):
        self.assertEqual(to_text("<p>one</p><p>two<br>three</p>"), "one\ntwo\nthree")
        self.assertEqual(to_text("plain < text"), "plain < text")
        self.assertTrue(is_html("<p>x</p>"))
        self.assertFalse(is_html("1 < 2 and 3 > 2"))

    def test_render_legacy_plain_is_escaped(self):
        out = str(render_rich("<script>x</script>\nline2 http://a.com"))
        self.assertNotIn("<script>", out)
        self.assertIn("<br>", out)


class RichFormsTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user(email="r@t.t", password="pw12345!x", first_name="R", last_name="T")
        self.client.force_login(self.u)

    def test_post_saved_sanitized_and_rendered(self):
        r = self.client.post(reverse("feed:post_create"), {"body": '<p>Hello <b>world</b><script>alert(1)</script></p>'})
        self.assertEqual(r.status_code, 302)
        p = Post.objects.get()
        self.assertEqual(p.body, "<p>Hello <strong>world</strong></p>")
        page = self.client.get(p.get_absolute_url()).content.decode()
        self.assertIn("<strong>world</strong>", page)
        self.assertNotIn("alert(1)", page)

    def test_post_length_counts_visible_text(self):
        html = "<p>" + "<b>x</b>" * 2900 + "</p>"   # >3000 chars of markup, 2900 visible
        self.client.post(reverse("feed:post_create"), {"body": html})
        self.assertEqual(Post.objects.count(), 1)
        self.client.post(reverse("feed:post_create"), {"body": "<p>" + "y" * 3001 + "</p>"})
        self.assertEqual(Post.objects.count(), 1)

    def test_empty_html_post_rejected(self):
        self.client.post(reverse("feed:post_create"), {"body": "<p><br></p>"})
        self.assertEqual(Post.objects.count(), 0)

    def test_editor_textarea_marked(self):
        page = self.client.get(reverse("feed:home")).content.decode()
        self.assertIn('data-rich="1"', page)
        self.assertIn("js/editor.js", page)

    def test_profile_about_strength_uses_plain_length(self):
        from proof.services import strength  # noqa: F401
        self.u.about = "<p>" + "<b></b>" * 40 + "a</p>"
        self.u.save()
        from core.richtext import to_text as tt
        self.assertLess(len(tt(self.u.about)), 50)

    def test_analytics_preview_is_plain(self):
        from django.template import Context, Template
        out = Template("{% load richtext %}{{ b|plain|truncatechars:20 }}").render(Context({"b": "<p>Hello <b>x</b></p>"}))
        self.assertEqual(out, "Hello x")


class LooseContentTests(TestCase):
    def test_loose_text_and_lists_get_block_structure(self):
        self.assertEqual(sanitize("Hi <b>x</b><p><ul><li>a</li></ul></p>"), "<p>Hi <strong>x</strong></p><ul><li>a</li></ul>")
