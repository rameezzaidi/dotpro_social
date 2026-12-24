import json
import time
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import ProfileView
from articles.models import Article, ArticleDonation
from creator import services
from creator.models import Campaign, CampaignDonation
from creator.tests_payments import SECRET, sign
from feed.models import Post, PostView

U = get_user_model()


def mk(email, verified=False):
    return U.objects.create_user(email=email, password="x12345678", first_name=email[0].upper(), last_name="T", is_verified=verified)


class CampaignTests(TestCase):
    def setUp(self):
        self.owner = mk("o@t.com", True)
        self.donor = mk("d@t.com")
        self.plain = mk("p@t.com")

    def make(self, **kw):
        d = dict(owner=self.owner, title="Help", story="Story", goal=Decimal("1000"))
        d.update(kw)
        return Campaign.objects.create(**d)

    def test_unverified_cannot_create(self):
        self.client.force_login(self.plain)
        r = self.client.post(reverse("creator:campaign_new"), {"title": "x", "story": "y", "goal": "100"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Campaign.objects.count(), 0)
        self.assertEqual(r["Location"], reverse("verification:status"))

    def test_verified_creates_and_limit(self):
        self.client.force_login(self.owner)
        for i in range(3):
            r = self.client.post(reverse("creator:campaign_new"), {"title": f"t{i}", "story": "s", "goal": "100"})
            self.assertEqual(r.status_code, 302)
        self.assertEqual(Campaign.objects.count(), 3)
        self.client.post(reverse("creator:campaign_new"), {"title": "t4", "story": "s", "goal": "100"})
        self.assertEqual(Campaign.objects.count(), 3)

    def test_goal_below_minimum_rejected(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("creator:campaign_new"), {"title": "t", "story": "s", "goal": "1"})
        self.assertEqual(Campaign.objects.count(), 0)

    def test_wallet_donation_credits_owner_minus_fee(self):
        c = self.make()
        services.topup(self.donor, Decimal("500"))
        self.client.force_login(self.donor)
        self.client.post(reverse("creator:campaign_donate", args=[c.pk]), {"method": "wallet", "amount": "100", "message": "go"})
        d = CampaignDonation.objects.get()
        self.assertEqual(d.status, "paid")
        fee, net = services.split(Decimal("100"))
        self.assertEqual(services.wallet_for(self.owner).balance, net)
        self.assertEqual(services.wallet_for(self.donor).balance, Decimal("400"))
        self.assertEqual(self.owner.notifications.count(), 1)

    def test_cannot_donate_to_own_or_closed_or_unverified_owner(self):
        c = self.make()
        services.topup(self.owner, Decimal("500"))
        self.client.force_login(self.owner)
        self.client.post(reverse("creator:campaign_donate", args=[c.pk]), {"method": "wallet", "amount": "100"})
        self.assertEqual(CampaignDonation.objects.count(), 0)
        services.topup(self.donor, Decimal("500"))
        self.client.force_login(self.donor)
        c.status = "closed"
        c.save()
        self.client.post(reverse("creator:campaign_donate", args=[c.pk]), {"method": "wallet", "amount": "100"})
        self.assertEqual(CampaignDonation.objects.count(), 0)
        c.status = "active"
        c.save()
        self.owner.is_verified = False
        self.owner.save()
        self.client.post(reverse("creator:campaign_donate", args=[c.pk]), {"method": "wallet", "amount": "100"})
        self.assertEqual(CampaignDonation.objects.count(), 0)
        self.assertEqual(self.client.get(reverse("creator:campaign", args=[c.pk])).status_code, 404)

    def test_expired_campaign_is_closed_for_donations(self):
        c = self.make(ends=timezone.localdate() - timezone.timedelta(days=1))
        self.assertFalse(c.is_open)

    def test_only_owner_closes(self):
        c = self.make()
        self.client.force_login(self.donor)
        self.assertEqual(self.client.post(reverse("creator:campaign_close", args=[c.pk])).status_code, 404)
        self.client.force_login(self.owner)
        self.client.post(reverse("creator:campaign_close", args=[c.pk]))
        c.refresh_from_db()
        self.assertEqual(c.status, "closed")

    def test_stripe_webhook_credits_once(self):
        from django.test import override_settings

        c = self.make()
        d = CampaignDonation.objects.create(campaign=c, donor=self.donor, amount=Decimal("50"), method="card", external_id="cs_1")
        event = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_1", "payment_status": "paid", "amount_total": 5000, "metadata": {"campaign_donation_id": str(d.pk)}}}}
        body = json.dumps(event).encode()
        ts = int(time.time())
        with override_settings(STRIPE_WEBHOOK_SECRET=SECRET):
            for _ in range(2):
                r = self.client.post(reverse("creator:stripe_webhook"), body, content_type="application/json", HTTP_STRIPE_SIGNATURE=sign(body, ts))
                self.assertEqual(r.status_code, 200)
        d.refresh_from_db()
        self.assertEqual(d.status, "paid")
        self.assertEqual(services.wallet_for(self.owner).balance, services.split(Decimal("50"))[1])

    def test_profile_shows_campaign_and_insights_only_to_owner(self):
        c = self.make()
        post = Post.objects.create(author=self.owner, body="hi")
        PostView.objects.create(post=post, viewer=self.donor)
        ProfileView.objects.create(viewer=self.donor, profile=self.owner)
        a = Article.objects.create(author=self.owner, title="A", slug="a", body="<p>x</p>", status="published", published_at=timezone.now(), views=7)
        ArticleDonation.objects.create(article=a, donor=self.donor, author=self.owner, amount=Decimal("100"), fee=Decimal("8"), status="paid")
        self.client.force_login(self.donor)
        html = self.client.get(self.owner.get_absolute_url()).content.decode()
        self.assertIn("Help", html)
        self.assertNotIn("Creator insights", html)
        self.client.force_login(self.owner)
        html = self.client.get(self.owner.get_absolute_url()).content.decode()
        self.assertIn("Creator insights", html)
        from creator.insights import profile_insights

        i = profile_insights(self.owner)
        self.assertEqual((i["profile_views_30"], i["impressions_30"], i["article_views"]), (1, 1, 7))
        self.assertEqual(i["art_earned"], Decimal("92"))

    def test_unverified_owner_hides_campaigns_and_sees_prompt(self):
        self.make()
        self.owner.is_verified = False
        self.owner.save()
        self.client.force_login(self.owner)
        html = self.client.get(self.owner.get_absolute_url()).content.decode()
        self.assertIn("verified members only", html)
        self.assertNotIn("camp-item", html)
