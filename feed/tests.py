from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from network.models import Connection
from notifications.models import Notification

from .models import Comment, Like, Post


class FlowTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user("a@x.com", "Pass#12345", first_name="Ali", last_name="Raza")
        self.b = User.objects.create_user("b@x.com", "Pass#12345", first_name="Sara", last_name="Khan")

    def test_register_and_login(self):
        r = self.client.post(reverse("accounts:register"), {
            "first_name": "New", "last_name": "User", "email": "new@x.com", "password1": "Str0ng#Pass99", "password2": "Str0ng#Pass99"})
        self.assertRedirects(r, reverse("accounts:profile_edit"))
        self.client.post(reverse("accounts:logout"))
        r = self.client.post(reverse("accounts:login"), {"username": "NEW@x.com", "password": "Str0ng#Pass99"})
        self.assertEqual(r.status_code, 302)

    def test_login_required(self):
        self.assertEqual(self.client.get(reverse("feed:home") + "?scope=connections").status_code, 302)

    def test_slug_unique(self):
        c = User.objects.create_user("c@x.com", "Pass#12345", first_name="Ali", last_name="Raza")
        self.assertNotEqual(self.a.slug, c.slug)

    def test_connection_post_like_comment_flow(self):
        self.client.force_login(self.a)
        self.client.post(reverse("network:connect", args=[self.b.id]))
        conn = Connection.objects.get()
        self.assertEqual(conn.status, "pending")
        self.assertTrue(Notification.objects.filter(recipient=self.b, kind="connection_request").exists())

        self.client.force_login(self.b)
        self.client.post(reverse("network:respond", args=[conn.pk, "accept"]))
        conn.refresh_from_db()
        self.assertEqual(conn.status, "accepted")

        self.client.post(reverse("feed:post_create"), {"body": "Hello network"})
        post = Post.objects.get()
        self.client.force_login(self.a)
        feed = self.client.get(reverse("feed:home") + "?scope=connections")
        self.assertContains(feed, "Hello network")  # connection ki post feed me

        r = self.client.post(reverse("feed:like", args=[post.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual((r.json()["liked"], r.json()["count"]), (True, 1))
        r = self.client.post(reverse("feed:like", args=[post.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual((r.json()["liked"], r.json()["count"]), (False, 0))
        self.client.post(reverse("feed:comment", args=[post.pk]), {"body": "Nice"})
        self.assertEqual(Comment.objects.count(), 1)
        self.assertEqual(Like.objects.count(), 0)
        self.assertTrue(Notification.objects.filter(recipient=self.b, kind="comment").exists())
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 200)

    def test_non_connection_post_hidden_but_in_discover(self):
        Post.objects.create(author=self.b, body="Secret hello")
        self.client.force_login(self.a)
        self.assertNotContains(self.client.get(reverse("feed:home") + "?scope=connections"), "Secret hello")
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=all"), "Secret hello")

    def test_cannot_delete_others_post(self):
        p = Post.objects.create(author=self.b, body="mine")
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(reverse("feed:post_delete", args=[p.pk])).status_code, 404)

    def test_profile_sections_and_search(self):
        self.client.force_login(self.a)
        self.client.post(reverse("accounts:skill_add"), {"name": "Python"})
        self.client.post(reverse("accounts:section_add", args=["experience"]), {
            "title": "Dev", "company": "Acme", "start_date": "2020-01-01", "is_current": "on"})
        self.client.post(reverse("accounts:section_add", args=["education"]), {"school": "DIHE", "start_year": 2013, "end_year": 2017})
        self.assertEqual(self.a.experiences.count(), 1)
        self.assertEqual(self.a.educations.count(), 1)
        r = self.client.get(self.a.get_absolute_url())
        self.assertContains(r, "Acme")
        self.assertContains(self.client.get(reverse("accounts:search"), {"q": "python"}), "Ali Raza")
        # end date bina current ke reject
        r = self.client.post(reverse("accounts:section_add", args=["experience"]), {"title": "X", "company": "Y", "start_date": "2020-01-01"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.a.experiences.count(), 1)

    def test_mutual_request_auto_accepts(self):
        self.client.force_login(self.a)
        self.client.post(reverse("network:connect", args=[self.b.id]))
        self.client.force_login(self.b)
        self.client.post(reverse("network:connect", args=[self.a.id]))
        self.assertEqual(Connection.objects.get().status, "accepted")


class SocialFeaturesTests(TestCase):
    """Share/repost, likers, impressions-reach, aur chat."""

    def setUp(self):
        self.a = User.objects.create_user("a@x.com", "Pass#12345", first_name="Ali", last_name="Raza")
        self.b = User.objects.create_user("b@x.com", "Pass#12345", first_name="Sara", last_name="Khan")
        self.c = User.objects.create_user("c@x.com", "Pass#12345", first_name="Zed", last_name="Lone")
        Connection.objects.create(sender=self.a, receiver=self.b, status="accepted")
        self.post = Post.objects.create(author=self.a, body="Hello world")

    def test_repost_rules(self):
        self.client.force_login(self.a)
        self.client.post(reverse("feed:repost", args=[self.post.pk]))
        self.assertFalse(Post.objects.filter(is_repost=True).exists())  # apni post repost nahi
        self.client.force_login(self.b)
        self.client.post(reverse("feed:repost", args=[self.post.pk]), {"body": "nice"})
        rp = Post.objects.get(is_repost=True)
        self.assertEqual((rp.author, rp.shared_from, rp.body), (self.b, self.post, "nice"))
        self.client.post(reverse("feed:repost", args=[self.post.pk]))
        self.assertEqual(Post.objects.filter(is_repost=True).count(), 1)  # duplicate nahi
        self.assertTrue(Notification.objects.filter(recipient=self.a, kind="share").exists())
        # repost ka repost original ko hi point karta hai
        self.client.force_login(self.c)
        self.client.post(reverse("feed:repost", args=[rp.pk]))
        self.assertEqual(Post.objects.get(author=self.c).shared_from, self.post)
        self.assertEqual(self.client.get(reverse("feed:home") + "?scope=all").status_code, 200)

    def test_original_deleted_repost_survives(self):
        Post.objects.create(author=self.b, is_repost=True, shared_from=self.post)
        self.post.delete()
        self.client.force_login(self.b)
        r = self.client.get(reverse("feed:home") + "?scope=connections")
        self.assertContains(r, "no longer available")

    def test_likers_page(self):
        Like.objects.create(user=self.b, post=self.post)
        self.client.force_login(self.c)
        r = self.client.get(reverse("feed:likes", args=[self.post.pk]))
        self.assertContains(r, "Sara Khan")

    def test_impressions_and_reach(self):
        from .models import PostView

        self.client.force_login(self.a)
        self.client.get(reverse("feed:home") + "?scope=connections")
        self.assertEqual(PostView.objects.count(), 0)  # author ka apna view nahi ginta
        self.client.force_login(self.b)
        self.client.get(reverse("feed:home") + "?scope=connections")
        self.client.get(reverse("feed:home") + "?scope=connections")  # 30 min ke andar dubara: dobara nahi ginta
        self.assertEqual(PostView.objects.count(), 1)
        self.client.force_login(self.c)
        self.client.get(reverse("feed:post_detail", args=[self.post.pk]))
        self.assertEqual(PostView.objects.count(), 2)
        self.client.force_login(self.a)
        r = self.client.get(reverse("feed:analytics"))
        self.assertEqual((r.context["m"]["impressions"], r.context["m"]["reach"]), (2, 2))
        self.assertEqual(self.client.get(reverse("feed:post_analytics", args=[self.post.pk])).status_code, 200)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("feed:post_analytics", args=[self.post.pk])).status_code, 404)  # sirf author

    def test_chat_flow(self):
        from chat.models import Message

        self.client.force_login(self.a)
        # non-connection ko pehla message "request" ban jata hai, doosra nahi (accept hone tak)
        r = self.client.post(reverse("chat:send", args=[self.c.id]), {"body": "hi"}, headers={"X-Requested-With": "XMLHttpRequest"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse("chat:send", args=[self.c.id]), {"body": "hi again"}, headers={"X-Requested-With": "XMLHttpRequest"})
        self.assertEqual(r.status_code, 403)
        Message.objects.all().delete()
        r = self.client.post(reverse("chat:send", args=[self.b.id]), {"body": "hello Sara"}, headers={"X-Requested-With": "XMLHttpRequest"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Message.objects.count(), 1)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("chat:unread")).json()["count"], 1)
        self.assertContains(self.client.get(reverse("chat:inbox")), "Ali Raza")
        self.assertContains(self.client.get(reverse("chat:thread", args=[self.a.id])), "hello Sara")
        self.assertEqual(self.client.get(reverse("chat:unread")).json()["count"], 0)  # thread kholne par read
        # poll: sirf naye messages
        last = Message.objects.get().id
        self.assertEqual(self.client.get(reverse("chat:poll", args=[self.a.id]) + f"?after={last}").json()["count"], 0)

    def test_share_post_in_chat(self):
        from chat.models import Message

        self.client.force_login(self.a)
        self.client.post(reverse("chat:share", args=[self.post.pk]), {"to": [self.b.id, self.c.id], "note": "dekho"})
        m = Message.objects.get()  # c connected nahi: skip
        self.assertEqual((m.shared_post, m.body), (self.post, "dekho"))
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("chat:thread", args=[self.a.id])), "Hello world")
        self.client.force_login(self.a)
        r = self.client.get(reverse("feed:home") + "?scope=connections")
        self.assertEqual(r.context["posts"][0].share_total, 1)
