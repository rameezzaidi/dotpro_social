from django.test import TestCase
from django.urls import reverse

from accounts.models import Experience, User
from feed.models import Mention, Post, PostTag
from feed.social import extract, linkify, trending
from moderation.services import block_user
from notifications.models import Notification


def mk(email, first, last="Tester", **kw):
    return User.objects.create_user(email=email, password="pw12345!x", first_name=first, last_name=last, **kw)


class ExtractTests(TestCase):
    def test_tags_and_mentions(self):
        tags, slugs = extract("Hello #Python and #python #2024 a&#39;b mail me@x.com @zain-malik. see http://x.com/#frag")
        self.assertEqual(tags, ["python"])
        self.assertEqual(slugs, ["zain-malik"])

    def test_urdu_hashtag(self):
        self.assertEqual(extract("#کراچی ٹیسٹ")[0], ["کراچی"])

    def test_linkify_skips_existing_links(self):
        out = linkify('<p>#go <a href="x">#no</a></p>', {})
        self.assertIn('href="/tags/go/"', out)
        self.assertNotIn('/tags/no/', out)


class SocialFlowTests(TestCase):
    def setUp(self):
        self.a, self.b = mk("a@t.t", "Alice"), mk("b@t.t", "Bobby")
        self.client.force_login(self.a)

    def post(self, body):
        return self.client.post(reverse("feed:post_create"), {"body": body})

    def test_hashtag_saved_and_page(self):
        self.post("<p>Shipping #Django things</p>")
        self.assertEqual(list(PostTag.objects.values_list("tag", flat=True)), ["django"])
        page = self.client.get(reverse("feed:tag", args=["django"])).content.decode()
        self.assertIn("Shipping", page)
        self.assertIn('href="/tags/django/"', page)
        self.assertEqual(trending()[0]["tag"], "django")

    def test_mention_notifies_and_links(self):
        self.post("<p>hi @%s welcome</p>" % self.b.slug)
        self.assertEqual(Mention.objects.count(), 1)
        n = Notification.objects.get(kind="mention")
        self.assertEqual(n.recipient, self.b)
        p = Post.objects.get()
        html = self.client.get(p.get_absolute_url()).content.decode()
        self.assertIn('class="mention"', html)

    def test_no_self_or_blocked_mention(self):
        block_user(self.b, self.a)
        self.post("@%s and @%s" % (self.a.slug, self.b.slug))
        self.assertEqual(Mention.objects.count(), 0)
        self.assertEqual(Notification.objects.filter(kind="mention").count(), 0)

    def test_mention_lookup(self):
        r = self.client.get(reverse("feed:mentions"), {"q": "Bob"}).json()
        self.assertEqual(r["items"][0]["slug"], self.b.slug)
        self.assertEqual(self.client.get(reverse("feed:mentions"), {"q": ""}).json()["items"], [])

    def test_post_search_uses_plain_text(self):
        self.post("<p>Learning <b>Kubernetes</b> today #devops</p>")
        r = self.client.get(reverse("accounts:search"), {"type": "posts", "q": "kubernetes"}).content.decode()
        self.assertIn("Learning", r)
        r = self.client.get(reverse("accounts:search"), {"type": "posts", "q": "strong"}).content.decode()
        self.assertIn("No matching posts", r)
        r = self.client.get(reverse("accounts:search"), {"type": "posts", "q": "#devops"}).content.decode()
        self.assertIn("Learning", r)

    def test_people_filters(self):
        Experience.objects.create(user=self.b, title="Dev", company="Acme Ltd", start_date="2020-01-01")
        self.b.open_to_work = True
        self.b.location = "Lahore"
        self.b.save()
        s = lambda **kw: self.client.get(reverse("accounts:search"), kw).content.decode()
        self.assertIn("Bobby", s(company="acme"))
        self.assertNotIn("Bobby", s(company="zzz"))
        self.assertIn("Bobby", s(location="lahore", open="1"))
        self.assertNotIn("Bobby", s(verified="1"))

    def test_home_shows_trending(self):
        self.post("#hello world")
        self.assertIn("Trending hashtags", self.client.get(reverse("feed:home")).content.decode())
