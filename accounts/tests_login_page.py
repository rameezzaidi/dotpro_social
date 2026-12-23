from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class LoginPage(TestCase):
    def setUp(self):
        get_user_model().objects.create_user(email="a@test.com", password="x12345678", first_name="A", last_name="B")

    def test_page_has_linkedin_style_fields(self):
        h = self.client.get(reverse("accounts:login")).content.decode()
        for k in ("Sign in", "Keep me signed in", "Join now", 'name="remember"'):
            self.assertIn(k, h)

    def test_keep_signed_in_checked_vs_unchecked(self):
        r = self.client.post(reverse("accounts:login"), {"username": "a@test.com", "password": "x12345678", "remember": "1"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.client.logout()
        r = self.client.post(reverse("accounts:login"), {"username": "a@test.com", "password": "x12345678"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_wrong_password_shows_error(self):
        r = self.client.post(reverse("accounts:login"), {"username": "a@test.com", "password": "nope"})
        self.assertContains(r, "Incorrect email or password")
