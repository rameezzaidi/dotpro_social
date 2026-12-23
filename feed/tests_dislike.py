from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from notifications.models import Notification

from .models import Dislike, Like, Post

U = get_user_model()


class DislikeTests(TestCase):
    def setUp(self):
        self.a = U.objects.create_user(email="a@test.com", password="x12345678", first_name="Au", last_name="T")
        self.b = U.objects.create_user(email="b@test.com", password="x12345678", first_name="Bu", last_name="T")
        self.post = Post.objects.create(author=self.a, body="Hello world")
        self.client.force_login(self.b)

    def test_toggle_and_exclusive_with_like(self):
        Like.objects.create(user=self.b, post=self.post)
        r = self.client.post(reverse("feed:dislike", args=[self.post.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json()["disliked"], True)
        self.assertFalse(Like.objects.filter(user=self.b, post=self.post).exists())
        self.client.post(reverse("feed:like", args=[self.post.pk]))
        self.assertFalse(Dislike.objects.filter(user=self.b, post=self.post).exists())
        self.assertTrue(Like.objects.filter(user=self.b, post=self.post).exists())
        self.client.post(reverse("feed:dislike", args=[self.post.pk]))
        r = self.client.post(reverse("feed:dislike", args=[self.post.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json()["disliked"], False)  # second click removes it

    def test_no_notification_and_count_only_for_author(self):
        self.client.post(reverse("feed:dislike", args=[self.post.pk]))
        self.assertFalse(Notification.objects.filter(recipient=self.a).exists())
        page = self.client.get(self.post.get_absolute_url())  # a disliked post leaves the feed but its page still opens
        self.assertContains(page, "Disliked")
        self.assertNotContains(page, "dislikes")  # other people do not see the count
        self.client.force_login(self.a)
        self.assertContains(self.client.get(self.post.get_absolute_url()), "1 dislikes")

    def test_cannot_dislike_hidden_post(self):
        hidden = Post.objects.create(author=self.a, body="Only mine", audience="connections")
        r = self.client.post(reverse("feed:dislike", args=[hidden.pk]))
        self.assertEqual(r.status_code, 404)
