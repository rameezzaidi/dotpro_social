import shutil
import struct
import tempfile
import zlib

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.richtext import sanitize
from feed.models import Post
from moderation.models import Report, UserBlock
from notifications.models import Notification

from . import services
from .models import Article, ArticleComment, ArticleView, Saved

U = get_user_model()
WORDS = " ".join(["word"] * 120)
TMP = tempfile.mkdtemp()


def png_bytes():
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def mk(email, first="A"):
    return U.objects.create_user(email=email, password="x12345678", first_name=first, last_name="T")


def publish(author, title="A good title here", body=None, **kw):
    a = Article(author=author)
    services.save_article(a, title=title, subtitle=kw.get("subtitle", ""), body=body or "<p>%s</p>" % WORDS, tags=kw.get("tags", "django"), publish=True)
    return a


@override_settings(MEDIA_ROOT=TMP)
class ArticleTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.a, self.b = mk("a@t.t", "Ann"), mk("b@t.t", "Bob")

    # --- sanitizer
    def test_sanitizer_article_mode(self):
        html = '<h1>T</h2><h2>Sub</h2><p>x<img src="/media/articles/inline/a.png" alt="hi"></p><img src="http://evil/x.png"><img src="/media/articles/inline/../a.png"><hr><script>1</script>'
        out = sanitize(html, article=True)
        self.assertIn("<h2>Sub</h2>", out)
        self.assertIn('<img src="/media/articles/inline/a.png"', out)
        self.assertNotIn("evil", out)
        self.assertNotIn("..", out)
        self.assertNotIn("script", out)
        self.assertIn("<hr>", out)
        plain = sanitize(html)                                              # normal posts never get images or h2
        self.assertNotIn("<img", plain)
        self.assertNotIn("<h2", plain)
        self.assertNotIn("<hr", plain)

    def test_events_and_js_urls_removed(self):
        out = sanitize('<p onclick="x()">a <a href="javascript:alert(1)">b</a> <img src="/media/articles/inline/a.png" onerror="x()"></p>', article=True)
        self.assertNotIn("onclick", out)
        self.assertNotIn("javascript", out)
        self.assertNotIn("onerror", out)

    # --- writing
    def test_publish_rules_and_stats(self):
        self.client.force_login(self.a)
        r = self.client.post(reverse("articles:write"), {"title": "Hi", "body": "<p>short</p>", "action": "publish"})
        art = Article.objects.get(author=self.a)
        self.assertEqual(art.status, "draft")                               # too short: kept as a draft, not lost
        self.assertEqual(r.status_code, 302)
        r = self.client.post(art.get_edit_url(), {"title": "A proper title", "body": "<h2>One</h2><p>%s</p>" % WORDS, "tags": "Django, #Hiring, django", "action": "publish", "allow_comments": "on"})
        art.refresh_from_db()
        self.assertEqual((art.status, art.tag_list), ("published", ["django", "hiring"]))
        self.assertTrue(art.published_at and art.slug and art.word_count >= 120 and art.reading_minutes >= 1)
        self.assertEqual(r.status_code, 302)

    def test_publish_can_share_to_feed(self):
        self.client.force_login(self.a)
        self.client.post(reverse("articles:write"), {"title": "Sharing is caring", "body": "<p>%s</p>" % WORDS, "action": "publish", "share": "on", "allow_comments": "on"})
        p = Post.objects.get(author=self.a)
        self.assertIn("Sharing is caring", p.body)
        self.assertIn("/articles/", p.body)

    def test_slug_unique_and_reserved(self):
        x, y = publish(self.a, "Same Title Here"), publish(self.b, "Same Title Here")
        self.assertNotEqual(x.slug, y.slug)
        z = publish(self.a, "write")
        self.assertNotEqual(z.slug, "write")

    def test_published_slug_does_not_change(self):
        art = publish(self.a, "First title here")
        slug = art.slug
        services.save_article(art, title="A completely new title", subtitle="", body=art.body, tags="", publish=True)
        self.assertEqual(art.slug, slug)

    def test_autosave_only_drafts(self):
        self.client.force_login(self.a)
        r = self.client.post(reverse("articles:write"), {"autosave": "1", "title": "Working title", "body": "<p>hello there</p>"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        d = r.json()
        self.assertTrue(d["ok"])
        art = Article.objects.get(pk=d["id"])
        self.assertEqual(art.status, "draft")
        live = publish(self.a, "Live article title")
        r = self.client.post(live.get_edit_url(), {"autosave": "1", "title": "Hacked", "body": "<p>x</p>"})
        live.refresh_from_db()
        self.assertEqual(live.title, "Live article title")
        self.assertFalse(r.json()["ok"])

    def test_cannot_edit_others(self):
        art = publish(self.a)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(art.get_edit_url()).status_code, 404)
        self.assertEqual(self.client.post(reverse("articles:delete", args=[art.pk])).status_code, 404)

    # --- reading
    def test_draft_private_published_visible(self):
        d = Article(author=self.a)
        services.save_article(d, title="Secret draft", subtitle="", body="<p>x</p>", tags="")
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(d.get_absolute_url()).status_code, 404)
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(d.get_absolute_url()).status_code, 200)
        pub = publish(self.a)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(pub.get_absolute_url()).status_code, 200)

    def test_unique_views(self):
        art = publish(self.a)
        self.client.force_login(self.b)
        for _ in range(3):
            self.client.get(art.get_absolute_url())
        self.client.force_login(self.a)
        self.client.get(art.get_absolute_url())                              # the author does not count
        art.refresh_from_db()
        self.assertEqual((art.views, ArticleView.objects.count()), (1, 1))

    def test_toc_and_heading_ids(self):
        body = "<h2>Intro</h2><p>%s</p><h2>Middle part</h2><h3>Detail</h3><p>x</p>" % WORDS
        art = publish(self.a, body=body)
        self.client.force_login(self.b)
        html = self.client.get(art.get_absolute_url()).content.decode()
        self.assertIn('id="middle-part"', html)
        self.assertIn("art-toc", html)

    def test_blocked_author_hidden(self):
        art = publish(self.a)
        UserBlock.objects.create(blocker=self.b, blocked=self.a)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(art.get_absolute_url()).status_code, 404)
        self.assertNotIn(art.title, self.client.get(reverse("articles:list")).content.decode())

    def test_like_comment_notify_delete(self):
        art = publish(self.a)
        self.client.force_login(self.b)
        r = self.client.post(reverse("articles:like", args=[art.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json(), {"liked": True, "count": 1})
        r = self.client.post(reverse("articles:like", args=[art.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json()["count"], 0)
        self.client.post(reverse("articles:comment", args=[art.pk]), {"body": "Nice one"})
        c = ArticleComment.objects.get()
        self.assertTrue(Notification.objects.filter(recipient=self.a, kind="article_comment").exists())
        third = mk("c@t.t", "Cy")
        self.client.force_login(third)
        self.assertEqual(self.client.post(reverse("articles:comment_delete", args=[c.pk])).status_code, 404)
        self.client.force_login(self.a)                                      # the author may remove comments
        self.client.post(reverse("articles:comment_delete", args=[c.pk]))
        self.assertEqual(ArticleComment.objects.count(), 0)

    def test_comments_off(self):
        art = publish(self.a)
        art.allow_comments = False
        art.save()
        self.client.force_login(self.b)
        self.assertEqual(self.client.post(reverse("articles:comment", args=[art.pk]), {"body": "x"}).status_code, 404)

    # --- saved
    def test_save_article_and_post(self):
        art = publish(self.a)
        post = Post.objects.create(author=self.a, body="<p>A post to keep</p>")
        self.client.force_login(self.b)
        self.client.post(reverse("articles:save", args=[art.pk]))
        self.client.post(reverse("articles:save_post", args=[post.pk]))
        html = self.client.get(reverse("articles:saved")).content.decode()
        self.assertIn(art.title, html)
        self.assertIn("A post to keep", html)
        self.client.post(reverse("articles:save", args=[art.pk]))             # toggle off
        self.assertEqual(Saved.objects.count(), 1)

    # --- images
    def test_inline_image_upload(self):
        self.client.force_login(self.a)
        r = self.client.post(reverse("articles:upload_image"), {"image": SimpleUploadedFile("a.png", png_bytes(), "image/png")})
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertTrue(d["url"].startswith("/media/articles/inline/"))
        self.assertIn(d["url"], sanitize('<p>x</p><img src="%s">' % d["url"], article=True))
        bad = self.client.post(reverse("articles:upload_image"), {"image": SimpleUploadedFile("a.png", b"<script>alert(1)</script>", "image/png")})
        self.assertEqual(bad.status_code, 400)
        bad = self.client.post(reverse("articles:upload_image"), {"image": SimpleUploadedFile("a.svg", b"<svg/>", "image/svg+xml")})
        self.assertEqual(bad.status_code, 400)

    def test_cover_checked(self):
        self.client.force_login(self.a)
        r = self.client.post(reverse("articles:write"), {"title": "Cover test title", "body": "<p>%s</p>" % WORDS, "action": "draft", "cover": SimpleUploadedFile("c.png", b"not an image", "image/png")})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Article.objects.exists())
        r = self.client.post(reverse("articles:write"), {"title": "Cover test title", "body": "<p>%s</p>" % WORDS, "action": "draft", "cover": SimpleUploadedFile("c.png", png_bytes(), "image/png")})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Article.objects.get().cover.name.startswith("articles/covers/"))

    # --- lists, pages
    def test_list_search_tag_scope(self):
        publish(self.a, "Django scaling tips", tags="django,scale")
        publish(self.b, "Hiring remote people", tags="hiring")
        self.client.force_login(self.b)
        r = self.client.get(reverse("articles:list"), {"q": "scaling"})
        self.assertContains(r, "Django scaling tips")
        self.assertNotContains(r, "Hiring remote people")
        r = self.client.get(reverse("articles:list"), {"tag": "hiring"})
        self.assertContains(r, "Hiring remote people")
        self.assertNotContains(r, "Django scaling tips")
        r = self.client.get(reverse("articles:list"), {"scope": "network"})
        self.assertEqual(r.status_code, 200)

    def test_mine_and_delete_and_pages_render(self):
        art = publish(self.a)
        self.client.force_login(self.a)
        for name in ("articles:mine", "articles:write", "articles:saved", "articles:list"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("articles:mine"), {"tab": "drafts"}).status_code, 200)
        self.assertEqual(self.client.get(art.get_edit_url()).status_code, 200)
        self.client.post(reverse("articles:delete", args=[art.pk]))
        self.assertFalse(Article.objects.exists())

    def test_profile_shows_articles(self):
        art = publish(self.a, "Visible on profile")
        self.client.force_login(self.b)
        self.assertContains(self.client.get(self.a.get_absolute_url()), art.title)

    def test_report_article(self):
        art = publish(self.a)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("moderation:report", args=["article", art.pk])).status_code, 200)
        self.client.post(reverse("moderation:report", args=["article", art.pk]), {"reason": "spam"})
        rep = Report.objects.get()
        self.assertEqual((rep.target_key, rep.target_user), ("article:%d" % art.pk, self.a))

    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get(reverse("articles:list")).status_code, 302)
