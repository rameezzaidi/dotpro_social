from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from feed.models import Post
from network.models import Connection

U = get_user_model()


class Audience(TestCase):
    def setUp(self):
        mk = lambda e, c="": U.objects.create_user(email=e, password="x12345678", first_name=e[0].upper(), last_name="T", country=c)
        self.me, self.friend, self.pk_user, self.uk_user = mk("me@t.t", "PK"), mk("f@t.t", "AE"), mk("p@t.t", "PK"), mk("u@t.t", "GB")
        Connection.objects.create(sender=self.me, receiver=self.friend, status="accepted")

    def post(self, **data):
        self.client.force_login(self.me)
        r = self.client.post(reverse("feed:post_create"), {"body": "hello world", **data})
        self.assertEqual(r.status_code, 302)
        return Post.objects.order_by("-id").first()

    def sees(self, user, post):
        self.client.force_login(user)
        return self.client.get(reverse("feed:post_detail", args=[post.pk])).status_code == 200

    def test_default_public(self):
        p = self.post()
        self.assertEqual(p.audience, "public")
        self.assertTrue(self.sees(self.uk_user, p))

    def test_connections_only(self):
        p = self.post(audience="connections")
        self.assertTrue(self.sees(self.friend, p)); self.assertTrue(self.sees(self.me, p))
        self.assertFalse(self.sees(self.pk_user, p))
        self.client.force_login(self.pk_user)
        self.assertNotContains(self.client.get(reverse("feed:home") + "?scope=all"), "hello world")
        self.assertNotContains(self.client.get(self.me.get_absolute_url()), "hello world")

    def test_regions(self):
        p = self.post(audience="regions", regions=["PK", "XX"])
        self.assertEqual(p.regions, ",PK,")
        self.assertTrue(self.sees(self.pk_user, p)); self.assertFalse(self.sees(self.uk_user, p)); self.assertFalse(self.sees(self.friend, p))
        self.client.force_login(self.pk_user)
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=all"), "hello world")
        self.client.force_login(self.uk_user)
        self.assertNotContains(self.client.get(reverse("feed:home") + "?scope=all"), "hello world")

    def test_regions_needs_a_country(self):
        n = Post.objects.count(); self.post.__func__  # noqa
        self.client.force_login(self.me)
        self.client.post(reverse("feed:post_create"), {"body": "x", "audience": "regions"})
        self.assertEqual(Post.objects.count(), n)

    def test_limited_post_cannot_be_reposted(self):
        p = self.post(audience="connections")
        self.client.force_login(self.friend)
        self.client.post(reverse("feed:repost", args=[p.pk]))
        self.assertFalse(Post.objects.filter(shared_from=p).exists())

    def test_composer_modal_on_home(self):
        self.client.force_login(self.me)
        h = self.client.get(reverse("feed:home")).content.decode()
        for k in ("post-dialog", "pd-drop", 'name="regions"', "pd-aud-btn"):
            self.assertIn(k, h)
