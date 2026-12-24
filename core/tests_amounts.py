from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from articles.models import Article
from creator import campaigns, services
from creator.models import Campaign

U = get_user_model()
BAD = ["NaN", "nan", "Infinity", "-Infinity", "sNaN", "1e999", ""]


class BadAmountTests(TestCase):
    def setUp(self):
        self.o = U.objects.create_user(email="o@t.com", password="x12345678", first_name="O", last_name="T", is_verified=True)
        self.d = U.objects.create_user(email="d@t.com", password="x12345678", first_name="D", last_name="T")
        self.art = Article.objects.create(author=self.o, title="A", slug="a", body="<p>x</p>", status="published", published_at=timezone.now())
        self.camp = Campaign.objects.create(owner=self.o, title="C", story="s", goal=Decimal("100"))
        services.topup(self.d, Decimal("100"))
        self.client.force_login(self.d)

    def test_donation_amounts_never_crash(self):
        for v in BAD:
            r = self.client.post(reverse("articles:donate", args=[self.art.pk]), {"method": "wallet", "amount_custom": v})
            self.assertEqual(r.status_code, 302, v)
            r = self.client.post(reverse("creator:campaign_donate", args=[self.camp.pk]), {"method": "wallet", "amount_custom": v})
            self.assertEqual(r.status_code, 302, v)
        self.assertEqual(services.wallet_for(self.d).balance, Decimal("100"))

    def test_topup_and_tip_amounts_never_crash(self):
        for v in BAD:
            self.assertEqual(self.client.post(reverse("creator:topup"), {"amount": v}).status_code, 302, v)
            self.assertEqual(self.client.post(reverse("creator:tip", args=[self.o.pk]), {"amount": v}).status_code, 302, v)

    def test_milestone_amounts_never_crash(self):
        from core.tests_hire import HireBase

        class T(HireBase):
            pass

        gig_client = self.o
        from hire import services as hs
        from hire.models import Gig

        g = Gig.objects.create(client=gig_client, title="Build", description="<p>x</p>", budget=Decimal("1000"), days=5)
        p = hs.submit_proposal(g, self.d, "<p>me</p>", Decimal("1000"), 4)
        c = hs.accept_proposal(p, gig_client)
        self.client.force_login(gig_client)
        for v in BAD + ["-5"]:
            r = self.client.post(reverse("hire:milestones", args=[c.pk]), {"title": "A", "amount": v})
            self.assertEqual(r.status_code, 302, v)
