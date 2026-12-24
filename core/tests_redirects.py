from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from creator import services
from decimal import Decimal

U = get_user_model()
EVIL = ["//evil.com/x", "https://evil.com/x", "/\\evil.com", "javascript:alert(1)"]


class OpenRedirectTests(TestCase):
    def setUp(self):
        self.a = U.objects.create_user(email="a@t.com", password="x12345678", first_name="A", last_name="T")
        self.b = U.objects.create_user(email="b@t.com", password="x12345678", first_name="B", last_name="T")
        self.client.force_login(self.a)
        services.topup(self.a, Decimal("100"))

    def test_tip_next_is_local_only(self):
        for bad in EVIL:
            r = self.client.post(reverse("creator:tip", args=[self.b.pk]), {"amount": "5", "next": bad})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r["Location"].startswith("/") and not r["Location"].startswith("//"), (bad, r["Location"]))
        r = self.client.post(reverse("creator:tip", args=[self.b.pk]), {"amount": "5", "next": "/network/"})
        self.assertEqual(r["Location"], "/network/")

    def test_block_next_is_local_only(self):
        for bad in EVIL:
            r = self.client.post(reverse("moderation:block", args=[self.b.pk]), {"next": bad})
            loc = r["Location"]
            self.assertTrue(loc.startswith("/") and not loc.startswith("//"), (bad, loc))
            U.objects.filter(pk=self.b.pk).update(is_active=True)
            from moderation.models import UserBlock
            UserBlock.objects.all().delete()

    def test_secret_key_derived_when_missing(self):
        import importlib, os
        from unittest import mock
        from config import settings as cfg

        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgres://u:p@h/db", "SECRET_KEY": ""}):
            importlib.reload(cfg)
            key = cfg.SECRET_KEY
        self.assertEqual(len(key), 64)
        self.assertNotIn("insecure", key)
        importlib.reload(cfg)
