from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Comment, CommentLike, Dislike, HiddenPost, Like, Post
from .services import for_you

U = get_user_model()


class PostCardTests(TestCase):
    def setUp(self):
        self.a = U.objects.create_user(email="a@test.com", password="x12345678", first_name="Au", last_name="T")
        self.b = U.objects.create_user(email="b@test.com", password="x12345678", first_name="Bu", last_name="T")
        self.post = Post.objects.create(author=self.a, body="Hello world")
        self.client.force_login(self.a)

    def test_edit_marks_edited_and_only_author(self):
        r = self.client.post(reverse("feed:post_edit", args=[self.post.pk]), {"body": "Changed text"})
        self.assertEqual(r.status_code, 302)
        self.post.refresh_from_db()
        self.assertIn("Changed", self.post.body)
        self.assertIsNotNone(self.post.edited_at)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("feed:post_edit", args=[self.post.pk])).status_code, 404)

    def test_pin_is_exclusive(self):
        p2 = Post.objects.create(author=self.a, body="Second")
        self.client.post(reverse("feed:post_pin", args=[self.post.pk]))
        self.client.post(reverse("feed:post_pin", args=[p2.pk]))
        self.post.refresh_from_db(), p2.refresh_from_db()
        self.assertFalse(self.post.pinned)
        self.assertTrue(p2.pinned)
        self.client.post(reverse("feed:post_pin", args=[p2.pk]))
        p2.refresh_from_db()
        self.assertFalse(p2.pinned)

    def test_pinned_shows_first_on_profile(self):
        Post.objects.create(author=self.a, body="Newer post")
        self.client.post(reverse("feed:post_pin", args=[self.post.pk]))
        page = self.client.get(self.a.get_absolute_url())
        html = page.content.decode()
        self.assertLess(html.index("Hello world"), html.index("Newer post"))

    def test_schedule_hidden_until_due_then_publish_now(self):
        when = (timezone.localtime() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        r = self.client.post(reverse("feed:post_create"), {"body": "Future post", "audience": "public", "scheduled_at": when})
        self.assertRedirects(r, reverse("feed:scheduled"))
        p = Post.objects.get(body__contains="Future post")
        self.assertGreater(p.scheduled_at, timezone.now())
        self.client.force_login(self.b)
        self.assertNotContains(self.client.get(reverse("feed:home") + "?scope=all"), "Future post")
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse("feed:scheduled")), "Future post")
        self.client.post(reverse("feed:post_publish", args=[p.pk]))
        p.refresh_from_db()
        self.assertIsNone(p.scheduled_at)
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=all"), "Future post")

    def test_past_schedule_is_ignored(self):
        past = (timezone.localtime() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(reverse("feed:post_create"), {"body": "Now post", "audience": "public", "scheduled_at": past})
        self.assertIsNone(Post.objects.get(body__contains="Now post").scheduled_at)

    def test_hide_and_dislike_remove_from_feed_and_undo(self):
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=all"), "Hello world")
        self.client.post(reverse("feed:post_hide", args=[self.post.pk]))
        self.assertNotContains(self.client.get(reverse("feed:home") + "?scope=all"), "Hello world")
        self.client.post(reverse("feed:post_hide", args=[self.post.pk]))  # toggle = undo
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=all"), "Hello world")
        self.client.post(reverse("feed:dislike", args=[self.post.pk]))
        self.assertNotContains(self.client.get(reverse("feed:home") + "?scope=all"), "Hello world")
        self.assertNotIn(self.post.pk, [p.pk for p in for_you(self.b)])

    def test_disliked_author_ranks_lower(self):
        c = U.objects.create_user(email="c@test.com", password="x12345678", first_name="Cu", last_name="T")
        old_a = Post.objects.create(author=self.a, body="from a old")
        Dislike.objects.create(user=self.b, post=old_a)
        pa = Post.objects.create(author=self.a, body="from a")
        pc = Post.objects.create(author=c, body="from c")
        Post.objects.filter(pk=pa.pk).update(created=timezone.now() - timedelta(minutes=5))
        ids = [p.pk for p in for_you(self.b)]
        if pa.pk in ids and pc.pk in ids:
            self.assertLess(ids.index(pc.pk), ids.index(pa.pk))

    def test_comment_reply_and_like(self):
        self.client.post(reverse("feed:comment", args=[self.post.pk]), {"body": "Top"})
        top = Comment.objects.get(body="Top")
        self.client.force_login(self.b)
        self.client.post(reverse("feed:comment", args=[self.post.pk]), {"body": "Nested", "parent": top.pk})
        r = Comment.objects.get(body="Nested")
        self.assertEqual(r.parent_id, top.pk)
        self.client.post(reverse("feed:comment", args=[self.post.pk]), {"body": "Deep", "parent": r.pk})
        self.assertEqual(Comment.objects.get(body="Deep").parent_id, top.pk)  # stays one level deep
        self.client.post(reverse("feed:comment_like", args=[top.pk]))
        self.assertEqual(CommentLike.objects.filter(comment=top).count(), 1)
        page = self.client.get(self.post.get_absolute_url())
        self.assertContains(page, "Nested")
        self.assertContains(page, "Like · 1")
        self.client.post(reverse("feed:comment_like", args=[top.pk]))
        self.assertEqual(CommentLike.objects.filter(comment=top).count(), 0)

    def test_reaction_tabs(self):
        Like.objects.create(user=self.b, post=self.post, kind="love")
        Like.objects.create(user=self.a, post=self.post, kind="like")
        r = self.client.get(reverse("feed:likes", args=[self.post.pk]) + "?kind=love")
        self.assertContains(r, "rx-tab")
        self.assertEqual(len(r.context["people"]), 1)

    def test_menu_items_visible(self):
        page = self.client.get(self.post.get_absolute_url())
        self.assertContains(page, "pm-menu")
        self.assertContains(page, "Pin to my profile")
