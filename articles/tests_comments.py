from unittest import mock

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Article, ArticleComment, ArticleCommentLike, ArticleReply

U = get_user_model()


class FacebookStyleCommentTests(TestCase):
    def setUp(self):
        self.w = U.objects.create_user(email="w@t.com", password="x12345678", first_name="Wri", last_name="Ter")
        self.r = U.objects.create_user(email="r@t.com", password="x12345678", first_name="Rea", last_name="Der")
        self.a = Article.objects.create(author=self.w, title="Hi", slug="hi", body="<p>x</p>", status="published", published_at=timezone.now())
        self.c = ArticleComment.objects.create(article=self.a, author=self.r, body="Nice read")
        self.client.force_login(self.r)

    def test_like_toggle_and_count(self):
        self.client.post(reverse("articles:comment_like", args=[self.c.pk]))
        self.assertEqual(ArticleCommentLike.objects.count(), 1)
        page = self.client.get(self.a.get_absolute_url())
        self.assertContains(page, "ac-likes")
        self.client.post(reverse("articles:comment_like", args=[self.c.pk]))
        self.assertEqual(ArticleCommentLike.objects.count(), 0)

    def test_reply_add_delete_and_notify(self):
        self.client.force_login(self.w)
        self.client.post(reverse("articles:reply_add", args=[self.c.pk]), {"body": "Thanks!"})
        r = ArticleReply.objects.get()
        self.assertEqual(r.author, self.w)
        from notifications.models import Notification
        self.assertTrue(Notification.objects.filter(recipient=self.r, actor=self.w).exists())
        page = self.client.get(self.a.get_absolute_url())
        self.assertContains(page, "Thanks!")
        self.client.post(reverse("articles:reply_delete", args=[r.pk]))
        self.assertEqual(ArticleReply.objects.count(), 0)

    def test_stranger_cannot_delete_reply(self):
        stranger = U.objects.create_user(email="s@t.com", password="x12345678", first_name="S", last_name="T")
        r = ArticleReply.objects.create(comment=self.c, author=self.w, body="hey")
        self.client.force_login(stranger)
        self.assertEqual(self.client.post(reverse("articles:reply_delete", args=[r.pk])).status_code, 404)

    def test_page_survives_missing_comment_tables(self):
        with mock.patch("articles.views.ArticleReply.objects") as m:
            m.filter.side_effect = DatabaseError("no table")
            page = self.client.get(self.a.get_absolute_url())
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Nice read")
        self.assertNotContains(page, 'data-ac-reply="')

    def test_owner_sees_donate_preview(self):
        self.client.force_login(self.w)
        page = self.client.get(self.a.get_absolute_url())
        self.assertContains(page, "donate-cta")
        self.assertContains(page, "You cannot donate to your own article")
        self.assertNotContains(page, "Pay from wallet")

    def test_setup_hint_only_when_tables_missing(self):
        self.client.force_login(self.w)
        self.assertNotContains(self.client.get(self.a.get_absolute_url()), "Setup needed")
        with mock.patch("articles.views._tables_ready", return_value=False):
            self.assertContains(self.client.get(self.a.get_absolute_url()), "Setup needed")
            self.client.force_login(self.r)  # a plain reader never sees the hint
            self.assertNotContains(self.client.get(self.a.get_absolute_url()), "Setup needed")
