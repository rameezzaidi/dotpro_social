from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Skill
from careers.models import Company
from creator.models import Transaction
from creator.services import wallet_for
from feed.models import Post
from leadgen.models import LeadForm
from moderation.models import UserBlock
from notifications.models import Notification

from . import services
from .models import AdCampaign, AdDay, AdSeen

U = get_user_model()


def fund(user, amount):
    w = wallet_for(user)
    w.balance = Decimal(amount)
    w.save()


@override_settings(ADS_CPM="100", ADS_MIN_BUDGET="5", ADS_MAX_BUDGET="10000")   # 0.10 per impression, easy numbers
class AdsTests(TestCase):
    def setUp(self):
        self.adv = U.objects.create_user(email="adv@t.com", password="x12345678", first_name="Adv", last_name="A", country="PK")
        self.v1 = U.objects.create_user(email="v1@t.com", password="x12345678", first_name="Vi", last_name="One", country="PK")
        self.v2 = U.objects.create_user(email="v2@t.com", password="x12345678", first_name="Vi", last_name="Two", country="AE")
        self.post = Post.objects.create(author=self.adv, body="Hello ads", audience="public")
        fund(self.adv, "100")

    def make(self, **kw):
        a = dict(owner=self.adv, objective="post", target=self.post, name="C1", headline="Hi", cta="learn", countries=[], skills="", network_only=False, budget="10", days=5)
        a.update(kw)
        return services.create_campaign(**a)

    def test_create_debits_wallet_and_logs(self):
        c = self.make()
        self.assertEqual(wallet_for(self.adv).balance, Decimal("90.00"))
        self.assertTrue(Transaction.objects.filter(wallet__user=self.adv, kind="ad_spend", amount=Decimal("-10.00")).exists())
        self.assertEqual(c.daily_budget, Decimal("2.00"))
        self.assertEqual(c.status, "active")

    def test_insufficient_balance_and_limits(self):
        fund(self.adv, "3")
        with self.assertRaises(services.AdError):
            self.make()
        self.assertEqual(AdCampaign.objects.count(), 0)
        self.assertEqual(wallet_for(self.adv).balance, Decimal("3"))
        fund(self.adv, "100")
        for bad in ({"budget": "1"}, {"budget": "99999"}, {"days": 0}, {"days": 91}):
            with self.assertRaises(services.AdError):
                self.make(**bad)

    def test_ownership_checks(self):
        other_post = Post.objects.create(author=self.v1, body="x", audience="public")
        with self.assertRaises(services.AdError):
            self.make(target=other_post)
        private = Post.objects.create(author=self.adv, body="p", audience="connections")
        with self.assertRaises(services.AdError):
            self.make(target=private)
        page = Company.objects.create(owner=self.v1, name="P1", slug="p1")
        with self.assertRaises(services.AdError):
            self.make(objective="page", target=page)
        form = LeadForm.objects.create(owner=self.v1, title="F")
        with self.assertRaises(services.AdError):
            self.make(objective="leads", target=form)
        self.assertEqual(wallet_for(self.adv).balance, Decimal("100"))

    def test_restricted_account_cannot_advertise(self):
        U.objects.filter(pk=self.adv.pk).update(restriction="limit")
        self.adv.refresh_from_db()
        with self.assertRaises(services.AdError):
            self.make()

    def test_delivery_targeting_country_skills_network(self):
        c = self.make(countries=["PK"])
        self.assertEqual([x.pk for x in services.pick(self.v1)], [c.pk])
        self.assertEqual(services.pick(self.v2), [])             # wrong country
        self.assertEqual(services.pick(self.adv), [])            # never your own ad
        c.delete()
        c = self.make(skills="Python, Excel")
        self.assertEqual(services.pick(self.v1), [])
        Skill.objects.create(user=self.v1, name="python")
        self.assertEqual([x.pk for x in services.pick(self.v1)], [c.pk])
        c.delete()
        c = self.make(network_only=True)
        self.assertEqual(services.pick(self.v1), [])

    def test_blocked_and_hidden_not_shown(self):
        c = self.make()
        UserBlock.objects.create(blocker=self.v1, blocked=self.adv)
        self.assertEqual(services.pick(self.v1), [])
        UserBlock.objects.all().delete()
        self.assertEqual(len(services.pick(self.v1)), 1)
        services.hide(c, self.v1)
        self.assertEqual(services.pick(self.v1), [])

    def test_impression_costs_and_frequency_cap(self):
        c = self.make(budget="50", days=1)
        for _ in range(3):
            self.assertTrue(services.record_impression(c, self.v1))
        c.refresh_from_db()
        self.assertEqual(c.spent, Decimal("0.3000"))
        self.assertEqual(services.pick(self.v1), [])             # 3 per day cap
        self.assertEqual(len(services.pick(self.v2)), 1)
        day = AdDay.objects.get(campaign=c)
        self.assertEqual((day.impressions, day.spent), (3, Decimal("0.3000")))

    def test_daily_budget_cap(self):
        c = self.make(budget="10", days=5, daily_budget="0.20")  # 2 impressions per day
        users = [self.v1, self.v2] + [U.objects.create_user(email=f"z{i}@t.com", password="x12345678") for i in range(3)]
        for u in users[:2]:
            services.record_impression(c, u)
        self.assertEqual(services.pick(users[2]), [])

    def test_exhausted_budget_completes_and_refunds(self):
        c = self.make(budget="5", days=1)
        users = [U.objects.create_user(email=f"u{i}@t.com", password="x12345678") for i in range(60)]
        shown = sum(1 for u in users if services.record_impression(c, u))
        self.assertEqual(shown, 50)                              # 5.00 / 0.10
        self.assertEqual(services.settle_due(), 1)
        c.refresh_from_db()
        self.assertEqual(c.status, "completed")
        self.assertEqual(wallet_for(self.adv).balance, Decimal("95.00"))
        self.assertTrue(Notification.objects.filter(recipient=self.adv, kind="ad_done").exists())
        self.assertEqual(services.settle_due(), 0)               # idempotent, no double refund
        self.assertEqual(wallet_for(self.adv).balance, Decimal("95.00"))

    def test_stop_refunds_unspent_once(self):
        c = self.make(budget="10")
        services.record_impression(c, self.v1)
        self.client.force_login(self.adv)
        self.client.post(reverse("ads:status", args=[c.pk, "stop"]))
        self.client.post(reverse("ads:status", args=[c.pk, "stop"]))
        c.refresh_from_db()
        self.assertEqual(c.status, "stopped")
        self.assertEqual(wallet_for(self.adv).balance, Decimal("99.90"))
        self.assertEqual(services.pick(self.v2), [])

    def test_pause_resume_and_owner_only(self):
        c = self.make()
        self.client.force_login(self.v1)
        self.assertEqual(self.client.post(reverse("ads:status", args=[c.pk, "pause"])).status_code, 404)
        self.client.force_login(self.adv)
        self.client.post(reverse("ads:status", args=[c.pk, "pause"]))
        c.refresh_from_db()
        self.assertEqual(c.status, "paused")
        self.assertEqual(services.pick(self.v1), [])
        self.client.post(reverse("ads:status", args=[c.pk, "resume"]))
        self.assertEqual(len(services.pick(self.v1)), 1)

    def test_click_counts_once_and_redirects(self):
        c = self.make()
        services.record_impression(c, self.v1)
        self.client.force_login(self.v1)
        r = self.client.get(reverse("ads:click", args=[c.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn(str(self.post.pk), r["Location"])
        self.client.get(reverse("ads:click", args=[c.pk]))
        self.assertEqual(AdDay.objects.get(campaign=c).clicks, 1)

    def test_page_ad_follow_is_attributed(self):
        page = Company.objects.create(owner=self.adv, name="Pg", slug="pg")
        c = self.make(objective="page", target=page)
        services.record_impression(c, self.v1)
        self.client.force_login(self.v1)
        r = self.client.get(reverse("ads:click", args=[c.pk]))
        self.assertEqual(r.status_code, 302)
        self.client.post(reverse("careers:company_follow", args=[page.slug]))
        self.assertEqual(AdDay.objects.get(campaign=c).results, 1)
        self.assertEqual(services.pick(self.v1), [])             # already following: not shown any more

    def test_lead_ad_is_attributed(self):
        form = LeadForm.objects.create(owner=self.adv, title="Quote")
        c = self.make(objective="leads", target=form)
        r = self.client.get(reverse("ads:click", args=[c.pk])) if False else None
        self.client.post(reverse("leadgen:public", args=[form.slug]) + f"?src=ad{c.pk}", {"name": "Sara", "email": "s@x.com", "phone": "+923001234567"})
        self.assertEqual(AdDay.objects.get(campaign=c).results, 1)

    def test_feed_shows_sponsored_and_charges(self):
        c = self.make()
        for i in range(4):
            Post.objects.create(author=self.v2, body=f"filler {i}", audience="public")
        self.client.force_login(self.v1)
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=all"), "Sponsored")
        c.refresh_from_db()
        self.assertEqual(c.spent, Decimal("0.1000"))

    def test_dashboard_and_detail_numbers(self):
        c = self.make()
        services.record_impression(c, self.v1)
        services.record_click(c, self.v1)
        self.client.force_login(self.adv)
        r = self.client.get(reverse("ads:dashboard"))
        self.assertContains(r, "C1")
        self.assertEqual(r.context["tot"]["impressions"], 1)
        self.assertEqual(r.context["tot"]["clicks"], 1)
        d = self.client.get(c.get_absolute_url())
        self.assertEqual(d.status_code, 200)
        self.client.force_login(self.v1)
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 404)

    def test_wizard_creates_campaign(self):
        self.client.force_login(self.adv)
        self.assertEqual(self.client.get(reverse("ads:new") + f"?post={self.post.pk}").status_code, 200)
        r = self.client.post(reverse("ads:new"), {"objective": "post", "post": self.post.pk, "name": "W", "headline": "Hey", "cta": "learn", "countries": ["PK"], "skills": "", "budget": "20", "days": "7"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        c = AdCampaign.objects.get()
        self.assertEqual((c.budget, c.country_list), (Decimal("20.00"), ["PK"]))
        self.assertEqual(wallet_for(self.adv).balance, Decimal("80.00"))

    def test_add_budget(self):
        c = self.make()
        services.add_budget(c, "5")
        c.refresh_from_db()
        self.assertEqual(c.budget, Decimal("15.00"))
        self.assertEqual(wallet_for(self.adv).balance, Decimal("85.00"))
