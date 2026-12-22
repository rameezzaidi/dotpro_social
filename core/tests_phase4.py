from django.test import TestCase
from django.urls import reverse

from accounts.models import ProfileView, Skill
from careers.models import Company
from community.models import FollowEvent, Group, GroupMember, PageMessage, PageThread, PageVisit
from feed.models import Comment, Post
from notifications.models import Notification

from .tests_phase3 import mk


class Base(TestCase):
    def setUp(self):
        self.a, self.b, self.c = mk("alice@t.co"), mk("bob@t.co"), mk("carol@t.co")
        self.client.force_login(self.a)


class ProfileViewTests(Base):
    def test_notifies_once_per_day(self):
        self.client.get(self.b.get_absolute_url())
        self.client.get(self.b.get_absolute_url())
        self.assertEqual(Notification.objects.filter(recipient=self.b, kind="profile_view", actor=self.a).count(), 1)
        self.assertEqual(ProfileView.objects.filter(profile=self.b).count(), 1)

    def test_self_view_ignored(self):
        self.client.get(self.a.get_absolute_url())
        self.assertFalse(ProfileView.objects.exists())

    def test_private_browsing(self):
        self.a.private_profile_views = True
        self.a.save()
        self.client.get(self.b.get_absolute_url())
        self.assertFalse(Notification.objects.filter(kind="profile_view").exists())
        v = ProfileView.objects.get()
        self.assertTrue(v.anonymous)
        self.client.force_login(self.b)
        r = self.client.get(reverse("accounts:profile_views"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Alice")

    def test_who_viewed_lists_name(self):
        self.client.get(self.b.get_absolute_url())
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("accounts:profile_views")), "Alice")


class PageTests(Base):
    def setUp(self):
        super().setUp()
        self.page = Company.objects.create(owner=self.b, name="Acme Labs")
        self.post = Post.objects.create(author=self.b, company=self.page, body="Hello world")

    def test_visit_logged_not_for_admin(self):
        self.client.get(self.page.get_absolute_url())
        self.client.get(self.page.get_absolute_url())
        self.assertEqual(PageVisit.objects.count(), 1)
        self.client.force_login(self.b)
        self.client.get(self.page.get_absolute_url())
        self.assertEqual(PageVisit.objects.count(), 1)

    def test_follow_notifies_owner_and_logs(self):
        self.client.post(reverse("careers:company_follow", args=[self.page.slug]))
        self.assertTrue(FollowEvent.objects.filter(company=self.page, followed=True).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.b, kind="page_follow").exists())

    def test_analytics_admin_only(self):
        url = reverse("community:page_analytics", args=[self.page.slug])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.page.admins.add(self.a)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.c)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_message_flow(self):
        r = self.client.post(reverse("community:page_message_user", args=[self.page.slug]), {"body": "Hi, pricing?"})
        self.assertEqual(r.status_code, 302)
        t = PageThread.objects.get()
        self.assertTrue(t.admin_unread)
        n = Notification.objects.get(recipient=self.b, kind="page_message")
        self.assertIn("inbox", n.url)
        # a stranger cannot read the inbox
        self.assertEqual(self.client.get(reverse("community:page_inbox_thread", args=[self.page.slug, t.pk])).status_code, 404)
        # owner replies
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("community:page_inbox_thread", args=[self.page.slug, t.pk])), "pricing")
        self.client.post(reverse("community:page_inbox_thread", args=[self.page.slug, t.pk]), {"body": "Sending a quote"})
        self.assertTrue(PageMessage.objects.filter(from_page=True).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.a, kind="page_reply").exists())
        t.refresh_from_db()
        self.assertTrue(t.user_unread and not t.admin_unread)

    def test_comment_as_page_and_moderation(self):
        self.page.admins.add(self.c)
        self.client.force_login(self.c)
        self.client.post(reverse("feed:comment", args=[self.post.pk]), {"body": "Thanks!", "as_page": "1"})
        cm = Comment.objects.get()
        self.assertTrue(cm.as_page)
        self.assertContains(self.client.get(self.post.get_absolute_url()), "Acme Labs")
        # a normal user's as_page flag is ignored
        self.client.force_login(self.a)
        self.client.post(reverse("feed:comment", args=[self.post.pk]), {"body": "Nice", "as_page": "1"})
        self.assertFalse(Comment.objects.get(author=self.a).as_page)
        # page admin can delete that user's comment
        self.client.force_login(self.c)
        self.client.post(reverse("feed:comment_delete", args=[Comment.objects.get(author=self.a).pk]))
        self.assertFalse(Comment.objects.filter(author=self.a).exists())

    def test_admin_can_post_as_page_and_see_post_analytics(self):
        self.page.admins.add(self.c)
        self.client.force_login(self.c)
        self.client.post(reverse("careers:company_post", args=[self.page.slug]), {"body": "From admin"})
        self.assertTrue(Post.objects.filter(company=self.page, author=self.c).exists())
        self.assertEqual(self.client.get(reverse("feed:post_analytics", args=[self.post.pk])).status_code, 200)
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("feed:post_analytics", args=[self.post.pk])).status_code, 404)

    def test_only_owner_manages_admins(self):
        url = reverse("community:page_admins", args=[self.page.slug])
        self.page.admins.add(self.a)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.b)
        self.client.post(url, {"email": "carol@t.co"})
        self.assertTrue(self.page.admins.filter(pk=self.c.pk).exists())


class GroupTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.b)
        self.client.post(reverse("community:group_new"), {"name": "Python Devs", "description": "d", "privacy": "public"})
        self.client.post(reverse("community:group_new"), {"name": "Secret Club", "description": "s", "privacy": "private"})
        self.pub, self.priv = Group.objects.get(name="Python Devs"), Group.objects.get(name="Secret Club")
        Post.objects.create(author=self.b, group=self.priv, body="secret plans")
        Post.objects.create(author=self.b, group=self.pub, body="public chatter")
        self.client.force_login(self.a)

    def test_creator_is_admin(self):
        self.assertTrue(self.pub.is_admin(self.b))

    def test_public_instant_join(self):
        self.client.post(reverse("community:group_join", args=[self.pub.slug]))
        self.assertTrue(self.pub.is_member(self.a))

    def test_private_needs_approval_and_hides_posts(self):
        self.assertNotContains(self.client.get(self.priv.get_absolute_url()), "secret plans")
        self.client.post(reverse("community:group_join", args=[self.priv.slug]))
        self.assertFalse(self.priv.is_member(self.a))
        self.assertTrue(Notification.objects.filter(recipient=self.b, kind="group_request").exists())
        self.assertNotContains(self.client.get(self.priv.get_absolute_url()), "secret plans")
        self.assertEqual(self.client.get(reverse("community:group_members", args=[self.priv.slug])).status_code, 404)
        # non-admin cannot approve
        m = GroupMember.objects.get(group=self.priv, user=self.a)
        self.client.post(reverse("community:group_member_action", args=[self.priv.slug, m.pk]), {"action": "approve"})
        m.refresh_from_db()
        self.assertEqual(m.status, "pending")
        self.client.force_login(self.b)
        self.client.post(reverse("community:group_member_action", args=[self.priv.slug, m.pk]), {"action": "approve"})
        self.assertTrue(self.priv.is_member(self.a))
        self.assertTrue(Notification.objects.filter(recipient=self.a, kind="group_approved").exists())
        self.client.force_login(self.a)
        self.assertContains(self.client.get(self.priv.get_absolute_url()), "secret plans")

    def test_private_post_hidden_everywhere_for_outsiders(self):
        p = Post.objects.get(body="secret plans")
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(reverse("feed:like", args=[p.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("feed:comment", args=[p.pk]), {"body": "x"}).status_code, 404)
        for scope in ("foryou", "connections", "all"):
            self.assertNotContains(self.client.get(reverse("feed:home") + f"?scope={scope}"), "secret plans")
        self.assertNotContains(self.client.get(self.b.get_absolute_url()), "secret plans")

    def test_member_sees_group_post_in_feed_and_can_post(self):
        self.client.post(reverse("community:group_join", args=[self.pub.slug]))
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=connections"), "public chatter")
        self.client.post(reverse("community:group_post", args=[self.pub.slug]), {"body": "hello group"})
        self.assertTrue(Post.objects.filter(group=self.pub, author=self.a).exists())
        # non-member cannot post
        self.client.force_login(self.c)
        self.client.post(reverse("community:group_post", args=[self.pub.slug]), {"body": "intruder"})
        self.assertFalse(Post.objects.filter(body="intruder").exists())

    def test_group_admin_can_delete_member_post(self):
        self.client.post(reverse("community:group_join", args=[self.pub.slug]))
        self.client.post(reverse("community:group_post", args=[self.pub.slug]), {"body": "spam"})
        p = Post.objects.get(body__contains="spam")
        self.client.force_login(self.c)
        self.assertEqual(self.client.post(reverse("feed:post_delete", args=[p.pk])).status_code, 404)
        self.client.force_login(self.b)
        self.client.post(reverse("feed:post_delete", args=[p.pk]))
        self.assertFalse(Post.objects.filter(pk=p.pk).exists())

    def test_last_admin_cannot_leave(self):
        self.client.force_login(self.b)
        self.client.post(reverse("community:group_leave", args=[self.pub.slug]))
        self.assertTrue(self.pub.is_member(self.b))
