import json
import time
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from creator import services
from creator.tests_payments import SECRET, sign
from notifications.models import Notification

from .models import Article, ArticleDonation

U = get_user_model()


class DonationTests(TestCase):
    def setUp(self):
        self.w = U.objects.create_user(email="w@t.com", password="x12345678", first_name="W", last_name="T")
        self.r = U.objects.create_user(email="r@t.com", password="x12345678", first_name="R", last_name="T")
        self.a = Article.objects.create(author=self.w, title="Hello", slug="hello", body="<p>x</p>", status="published", published_at=timezone.now())
        self.url = reverse("articles:donate", args=[self.a.pk])
        self.client.force_login(self.r)

    def bal(self, u):
        return services.wallet_for(u).balance

    def test_detail_shows_box_to_readers_not_author(self):
        self.assertContains(self.client.get(self.a.get_absolute_url()), "Pay from wallet")
        self.client.force_login(self.w)
        self.assertNotContains(self.client.get(self.a.get_absolute_url()), "Pay from wallet")

    def test_wallet_donation_min_five_and_fee(self):
        services.topup(self.r, 100)
        self.client.post(self.url, {"amount": "4", "method": "wallet"})
        self.assertFalse(ArticleDonation.objects.exists())
        self.client.post(self.url, {"amount": "5", "amount_custom": "", "method": "wallet", "message": "Great!"})
        d = ArticleDonation.objects.get()
        self.assertEqual((d.status, d.amount), ("paid", Decimal("5.00")))
        self.assertEqual(self.bal(self.r), Decimal("95"))
        self.assertEqual(self.bal(self.w), Decimal("4.50"))  # 10% platform fee
        self.assertTrue(Notification.objects.filter(recipient=self.w, kind="tip").exists())

    def test_custom_amount_overrides_preset(self):
        services.topup(self.r, 100)
        self.client.post(self.url, {"amount": "5", "amount_custom": "20", "method": "wallet"})
        self.assertEqual(ArticleDonation.objects.get().amount, Decimal("20.00"))

    def test_not_enough_balance_and_own_article_and_draft(self):
        self.client.post(self.url, {"amount": "5", "method": "wallet"})
        self.assertFalse(ArticleDonation.objects.exists())
        services.topup(self.w, 50)
        self.client.force_login(self.w)
        self.client.post(self.url, {"amount": "5", "method": "wallet"})
        self.assertFalse(ArticleDonation.objects.exists())
        self.a.status = "draft"
        self.a.save()
        self.client.force_login(self.r)
        self.assertEqual(self.client.post(self.url, {"amount": "5", "method": "wallet"}).status_code, 404)

    def test_card_disabled_without_stripe(self):
        self.client.post(self.url, {"amount": "5", "method": "card"})
        self.assertFalse(ArticleDonation.objects.exists())

    @override_settings(STRIPE_SECRET_KEY="sk_test", STRIPE_WEBHOOK_SECRET=SECRET)
    def test_card_flow_webhook_credits_author_once(self):
        class R:
            status_code = 200

            def json(self):
                return {"id": "cs_d1", "url": "https://checkout.stripe.test/d"}

        with mock.patch("requests.post", return_value=R()) as post:
            r = self.client.post(self.url, {"amount": "10", "method": "card", "anonymous": "on", "message": "hi"})
        self.assertEqual(r["Location"], "https://checkout.stripe.test/d")
        self.assertEqual(post.call_args.kwargs["data"]["line_items[0][price_data][unit_amount]"], "1000")
        d = ArticleDonation.objects.get()
        self.assertEqual((d.status, self.bal(self.w)), ("pending", 0))
        ev = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_d1", "payment_status": "paid", "amount_total": 1000, "metadata": {"donation_id": str(d.pk)}}}}
        body = json.dumps(ev).encode()
        for _ in range(2):
            self.assertEqual(self.client.post(reverse("creator:stripe_webhook"), body, content_type="application/json", HTTP_STRIPE_SIGNATURE=sign(body)).status_code, 200)
        d.refresh_from_db()
        self.assertEqual((d.status, self.bal(self.w)), ("paid", Decimal("9.00")))
        # shown as anonymous
        self.client.force_login(self.w)
        page = self.client.get(reverse("creator:hub"))
        self.assertContains(page, "Anonymous")
        self.assertNotContains(page, "R T")

    @override_settings(STRIPE_SECRET_KEY="sk_test", STRIPE_WEBHOOK_SECRET=SECRET)
    def test_webhook_amount_mismatch_not_credited(self):
        d = ArticleDonation.objects.create(article=self.a, donor=self.r, author=self.w, amount=Decimal("10"), method="card", external_id="cs_x")
        ev = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_x", "payment_status": "paid", "amount_total": 100, "metadata": {"donation_id": str(d.pk)}}}}
        body = json.dumps(ev).encode()
        self.client.post(reverse("creator:stripe_webhook"), body, content_type="application/json", HTTP_STRIPE_SIGNATURE=sign(body))
        d.refresh_from_db()
        self.assertEqual((d.status, self.bal(self.w)), ("failed", 0))

    def test_setup_test_accounts_command(self):
        call_command("setup_test_accounts", password="Test#Pass2026", credit=50)
        self.assertTrue(U.objects.get(email="reader@test.pronet").check_password("Test#Pass2026"))
        self.assertEqual(self.bal(U.objects.get(email="reader@test.pronet")), 50)
        self.assertTrue(Article.objects.filter(slug="test-article-for-donations", status="published").exists())
        call_command("setup_test_accounts", password="Other#Pass2026")  # idempotent
        self.assertEqual(Article.objects.filter(slug="test-article-for-donations").count(), 1)


class ArticlePageRobustnessTests(TestCase):
    def setUp(self):
        self.w = U.objects.create_user(email="rw@t.com", password="x12345678", first_name="W", last_name="T")
        self.client.force_login(self.w)

    def test_untitled_draft_page_opens_for_owner(self):
        a = Article.objects.create(author=self.w, title="", slug="draft", body="", status="draft")
        r = self.client.get(a.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Pay from wallet")

    def test_page_survives_missing_donation_table(self):
        from django.db import ProgrammingError

        a = Article.objects.create(author=self.w, title="T", slug="t", body="<p>x</p>", status="published", published_at=timezone.now())
        r2 = U.objects.create_user(email="rr@t.com", password="x12345678", first_name="R", last_name="T")
        self.client.force_login(r2)
        with mock.patch("articles.models.ArticleDonation.objects.filter", side_effect=ProgrammingError("relation does not exist")):
            pass
        with mock.patch("django.db.models.query.QuerySet.aggregate", side_effect=ProgrammingError("relation does not exist")):
            r = self.client.get(a.get_absolute_url())
        self.assertEqual(r.status_code, 200)


class CurrencyDisplayTests(TestCase):
    def setUp(self):
        self.w = U.objects.create_user(email="cw@t.com", password="x12345678", first_name="W", last_name="T")
        self.r = U.objects.create_user(email="cr@t.com", password="x12345678", first_name="R", last_name="T")
        self.a = Article.objects.create(author=self.w, title="Cur", slug="cur", body="<p>x</p>", status="published", published_at=timezone.now())
        self.client.force_login(self.r)

    def test_usd_presets(self):
        page = self.client.get(self.a.get_absolute_url())
        for v in ("$5", "$10", "$25", "$50"):
            self.assertContains(page, f"<span>{v}</span>")

    def test_pkr_presets_and_minimum(self):
        from django.test import override_settings
        with override_settings(PAYMENT_CURRENCY="pkr", MIN_DONATION=500):
            page = self.client.get(self.a.get_absolute_url())
            for v in ("Rs 500", "Rs 1000", "Rs 2500", "Rs 5000"):
                self.assertContains(page, f"<span>{v}</span>")
            self.assertContains(page, "Minimum Rs 500")
