from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Article, ArticleDislike, ArticleLike

U = get_user_model()


class ArticleReactionTests(TestCase):
    def setUp(self):
        self.w = U.objects.create_user(email="w@t.com", password="x12345678", first_name="W", last_name="T")
        self.r = U.objects.create_user(email="r@t.com", password="x12345678", first_name="R", last_name="T")
        self.a = Article.objects.create(author=self.w, title="Hi", slug="hi", body="<p>x</p>", status="published", published_at=timezone.now())
        self.client.force_login(self.r)

    def test_like_and_dislike_exclude_each_other(self):
        self.client.post(reverse("articles:like", args=[self.a.pk]))
        self.assertEqual(ArticleLike.objects.count(), 1)
        self.client.post(reverse("articles:dislike", args=[self.a.pk]))
        self.assertEqual((ArticleLike.objects.count(), ArticleDislike.objects.count()), (0, 1))
        self.client.post(reverse("articles:like", args=[self.a.pk]))
        self.assertEqual((ArticleLike.objects.count(), ArticleDislike.objects.count()), (1, 0))
        self.client.post(reverse("articles:dislike", args=[self.a.pk]))
        self.client.post(reverse("articles:dislike", args=[self.a.pk]))  # toggle off
        self.assertEqual(ArticleDislike.objects.count(), 0)

    def test_dislike_count_visible_only_to_author(self):
        self.client.post(reverse("articles:dislike", args=[self.a.pk]))
        page = self.client.get(self.a.get_absolute_url())
        self.assertContains(page, "Disliked")
        self.assertNotContains(page, "dislikes (private)")
        self.client.force_login(self.w)
        mine = self.client.get(self.a.get_absolute_url())
        self.assertContains(mine, "dislikes (private)")
        self.assertNotContains(mine, 'name="dislike"')
        self.client.post(reverse("articles:dislike", args=[self.a.pk]))  # author cannot dislike own article
        self.assertEqual(ArticleDislike.objects.count(), 1)

    def test_action_bar_has_donate_and_comment_box(self):
        page = self.client.get(self.a.get_absolute_url())
        self.assertContains(page, 'href="#donate"')
        self.assertContains(page, "data-ac-form")
        self.client.post(reverse("articles:comment", args=[self.a.pk]), {"body": "Nice read"})
        self.assertContains(self.client.get(self.a.get_absolute_url()), "Nice read")


class DislikeTableMissingTests(TestCase):
    def test_page_and_like_survive_missing_dislike_table(self):
        from unittest import mock

        from django.db import ProgrammingError

        w = U.objects.create_user(email="mw@t.com", password="x12345678", first_name="W", last_name="T")
        r = U.objects.create_user(email="mr@t.com", password="x12345678", first_name="R", last_name="T")
        a = Article.objects.create(author=w, title="Hi", slug="hi2", body="<p>x</p>", status="published", published_at=timezone.now())
        self.client.force_login(r)
        boom = ProgrammingError("relation does not exist")
        with mock.patch("articles.models.ArticleDislike.objects.filter", side_effect=boom):
            page = self.client.get(a.get_absolute_url())
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, "Dislike")
            self.assertEqual(self.client.post(reverse("articles:like", args=[a.pk])).status_code, 302)
        self.assertEqual(ArticleLike.objects.count(), 1)
