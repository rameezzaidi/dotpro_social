from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from creator import services as wallet
from hire import services
from hire.models import Contract, Gig, Milestone, Proposal, TalentProfile, TalentUnlock
from notifications.models import Notification
from proof.models import Assessment, Attempt
from trust.services import pending_feedback


def mk(email, first):
    return User.objects.create_user(email=email, password="pw12345!x", first_name=first, last_name="T")


class HireBase(TestCase):
    def setUp(self):
        self.client_u, self.free, self.other = mk("c@t.t", "Client"), mk("f@t.t", "Free"), mk("o@t.t", "Other")
        self.g = Gig.objects.create(client=self.client_u, title="Build site", description="<p>x</p>", budget=Decimal("1000"), days=5)

    def contract(self, price="1000"):
        p = services.submit_proposal(self.g, self.free, "<p>me</p>", Decimal(price), 4)
        return services.accept_proposal(p, self.client_u)


@override_settings(HIRE_FEE_PERCENT=8)
class EscrowTests(HireBase):
    def bal(self, u):
        return wallet.wallet_for(u).balance

    def test_full_happy_path_and_fee(self):
        c = self.contract()
        m = c.milestones.get()
        wallet.topup(self.client_u, 1500)
        services.fund(m, self.client_u)
        self.assertEqual(self.bal(self.client_u), Decimal("500"))
        self.assertEqual(services.escrow_held(self.client_u), Decimal("1000"))
        services.submit_work(m, self.free, "done")
        services.release(m, self.client_u)
        self.assertEqual(self.bal(self.free), Decimal("920.00"))          # 1000 - 8%
        c.refresh_from_db()
        self.assertEqual(c.status, "completed")
        self.assertEqual(Gig.objects.get(pk=self.g.pk).status, "completed")
        self.assertEqual(services.escrow_held(self.client_u), 0)
        self.assertTrue(Notification.objects.filter(recipient=self.free, kind="gig_released").exists())
        # both can now leave feedback
        self.assertEqual(len([x for x in pending_feedback(self.client_u) if x[0] == "gig"]), 1)
        self.assertEqual(len([x for x in pending_feedback(self.free) if x[0] == "gig"]), 1)

    def test_cannot_fund_without_balance_and_money_never_goes_negative(self):
        c = self.contract()
        with self.assertRaises(services.HireError):
            services.fund(c.milestones.get(), self.client_u)
        self.assertEqual(self.bal(self.client_u), 0)

    def test_double_fund_and_double_release_blocked(self):
        c = self.contract()
        m = c.milestones.get()
        wallet.topup(self.client_u, 3000)
        services.fund(m, self.client_u)
        with self.assertRaises(services.HireError):
            services.fund(m, self.client_u)
        services.release(m, self.client_u)
        with self.assertRaises(services.HireError):
            services.release(m, self.client_u)
        self.assertEqual(self.bal(self.free), Decimal("920.00"))

    def test_only_right_people_can_act(self):
        c = self.contract()
        m = c.milestones.get()
        wallet.topup(self.client_u, 1000)
        with self.assertRaises(services.HireError):
            services.fund(m, self.free)
        services.fund(m, self.client_u)
        with self.assertRaises(services.HireError):
            services.submit_work(m, self.client_u)
        services.submit_work(m, self.free)
        with self.assertRaises(services.HireError):
            services.release(m, self.free)
        with self.assertRaises(services.HireError):
            services.release(m, self.other)

    def test_milestones_split_must_add_up(self):
        c = self.contract()
        with self.assertRaises(services.HireError):
            services.set_milestones(c, self.client_u, [("A", 400), ("B", 500)])
        services.set_milestones(c, self.client_u, [("A", 400), ("B", 600)])
        wallet.topup(self.client_u, 1000)
        first = c.milestones.first()
        services.fund(first, self.client_u)
        with self.assertRaises(services.HireError):                       # locked after funding started
            services.set_milestones(c, self.client_u, [("A", 1000)])
        services.release(first, self.client_u)
        c.refresh_from_db()
        self.assertEqual(c.status, "active")                              # second milestone still open

    def test_revision_then_refund_by_freelancer(self):
        c = self.contract()
        m = c.milestones.get()
        wallet.topup(self.client_u, 1000)
        services.fund(m, self.client_u)
        services.submit_work(m, self.free)
        services.request_revision(m, self.client_u, "colors")
        m.refresh_from_db()
        self.assertEqual(m.status, "funded")
        services.refund_by_freelancer(m, self.free)
        self.assertEqual(self.bal(self.client_u), Decimal("1000"))
        c.refresh_from_db()
        self.assertEqual(c.status, "cancelled")

    def test_dispute_resolved_by_staff_both_ways(self):
        for pay in (True, False):
            Gig.objects.all().delete()
            Notification.objects.all().delete()
            self.g = Gig.objects.create(client=self.client_u, title="G", description="<p>x</p>", budget=100)
            c = self.contract("100")
            m = c.milestones.get()
            wallet.topup(self.client_u, 100)
            services.fund(m, self.client_u)
            before_client, before_free = self.bal(self.client_u), self.bal(self.free)
            with self.assertRaises(services.HireError):
                services.dispute(m, self.client_u, " ")
            services.dispute(m, self.free, "Client is silent")
            m.refresh_from_db()
            self.assertEqual(m.status, "disputed")
            with self.assertRaises(services.HireError):
                services.release(m, self.client_u)                        # frozen
            services.resolve_dispute(m, mk("s%s@t.t" % pay, "Staff"), pay)
            if pay:
                self.assertEqual(self.bal(self.free) - before_free, Decimal("92.00"))
            else:
                self.assertEqual(self.bal(self.client_u) - before_client, Decimal("100"))

    def test_auto_release_after_seven_days(self):
        c = self.contract()
        m = c.milestones.get()
        wallet.topup(self.client_u, 1000)
        services.fund(m, self.client_u)
        services.submit_work(m, self.free)
        self.assertEqual(services.auto_release_overdue(), 0)
        Milestone.objects.filter(pk=m.pk).update(submitted_at=timezone.now() - timedelta(days=8))
        self.assertEqual(services.auto_release_overdue(), 1)
        self.assertEqual(self.bal(self.free), Decimal("920.00"))
        self.assertEqual(services.auto_release_overdue(), 0)

    def test_proposal_rules(self):
        with self.assertRaises(services.HireError):
            services.submit_proposal(self.g, self.client_u, "x", 500, 3)   # own gig
        services.submit_proposal(self.g, self.free, "x", 500, 3)
        services.submit_proposal(self.g, self.free, "y", 600, 3)           # update, not duplicate
        self.assertEqual(Proposal.objects.count(), 1)
        from moderation.services import block_user
        block_user(self.client_u, self.other)
        with self.assertRaises(services.HireError):
            services.submit_proposal(self.g, self.other, "x", 500, 3)

    def test_accepting_rejects_others_and_closes_bidding(self):
        services.submit_proposal(self.g, self.other, "o", 400, 3)
        c = self.contract()
        self.assertEqual(Proposal.objects.get(freelancer=self.other).status, "rejected")
        self.assertEqual(Gig.objects.get(pk=self.g.pk).status, "in_progress")
        with self.assertRaises(services.HireError):
            services.submit_proposal(self.g, mk("n@t.t", "New"), "x", 1, 1)


class HireViewTests(HireBase):
    def test_web_flow(self):
        cl = self.client
        cl.force_login(self.free)
        r = cl.post(reverse("hire:bid", args=[self.g.pk]), {"cover": "I can do it", "price": "900", "days": "4"})
        self.assertEqual(Proposal.objects.count(), 1)
        cl.force_login(self.client_u)
        html = cl.get(self.g.get_absolute_url()).content.decode(); self.assertIn("hire/proposal/%d/accept" % Proposal.objects.get().pk, html)
        p = Proposal.objects.get()
        r = cl.post(reverse("hire:accept", args=[p.pk]))
        c = Contract.objects.get()
        self.assertRedirects(r, c.get_absolute_url())
        wallet.topup(self.client_u, 900)
        m = c.milestones.get()
        cl.post(reverse("hire:fund", args=[m.pk]))
        self.assertEqual(Milestone.objects.get().status, "funded")
        cl.force_login(self.free)
        cl.post(reverse("hire:submit", args=[m.pk]), {"note": "ok"})
        self.assertEqual(Milestone.objects.get().status, "submitted")
        cl.force_login(self.client_u)
        cl.post(reverse("hire:release", args=[m.pk]))
        self.assertEqual(Milestone.objects.get().status, "released")
        page = cl.get(c.get_absolute_url()).content.decode()
        self.assertIn("Rate your experience", page)

    def test_strangers_cannot_see_contract_or_act(self):
        c = self.contract()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 404)
        wallet.topup(self.client_u, 1000)
        self.client.post(reverse("hire:fund", args=[c.milestones.get().pk]))
        self.assertEqual(c.milestones.get().status, "pending")
        self.assertEqual(self.client.post(reverse("hire:release", args=[c.milestones.get().pk])).status_code, 404)

    def test_gig_form_sanitizes_and_validates(self):
        self.client.force_login(self.client_u)
        self.client.post(reverse("hire:gig_new"), {"title": "T", "description": "<p>hi</p><script>alert(1)</script>", "skills": "django", "budget": "50", "days": "3"})
        self.assertEqual(Gig.objects.filter(title="T").count(), 0)         # budget too low
        self.client.post(reverse("hire:gig_new"), {"title": "T", "description": "<p>hi</p><script>alert(1)</script>", "skills": "django", "budget": "500", "days": "3"})
        g = Gig.objects.get(title="T")
        self.assertNotIn("script", g.description)

    def test_pages_render(self):
        self.client.force_login(self.client_u)
        for name in ("hire:gigs", "hire:mine", "hire:gig_new", "hire:talent", "hire:talent_me"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


@override_settings(TALENT_UNLOCK_PRICE=200)
class TalentTests(TestCase):
    def setUp(self):
        self.emp, self.cand, self.nolist = mk("e@t.t", "Emp"), mk("c@t.t", "Cand"), mk("n@t.t", "Nolist")
        self.a = Assessment.objects.create(slug="php-hire-test", title="PHP hire", skill_name="PHP")
        for u in (self.cand, self.nolist):
            Attempt.objects.create(user=u, assessment=self.a, score=88, passed=True)
        TalentProfile.objects.create(user=self.cand, listed=True, note="open")
        self.cand.whatsapp = "+923001234567"
        self.cand.save()

    def test_only_listed_and_verified_show_up(self):
        self.client.force_login(self.emp)
        page = self.client.get(reverse("hire:talent")).content.decode()
        self.assertIn("Cand T", page)
        self.assertNotIn("Nolist", page)
        self.assertNotIn("c@t.t", page)                                    # contact hidden
        self.assertNotIn("3001234567", page)
        self.assertIn("PHP · 88%", page)

    def test_filters(self):
        self.client.force_login(self.emp)
        self.assertIn("Cand T", self.client.get(reverse("hire:talent"), {"skill": "php", "min": 80}).content.decode())
        self.assertNotIn("Cand T", self.client.get(reverse("hire:talent"), {"skill": "php", "min": 95}).content.decode())
        self.assertNotIn("Cand T", self.client.get(reverse("hire:talent"), {"skill": "java"}).content.decode())

    def test_unlock_charges_once_and_reveals(self):
        self.client.force_login(self.emp)
        r = self.client.post(reverse("hire:talent_unlock", args=[self.cand.pk]))
        self.assertEqual(wallet.wallet_for(self.emp).balance, 0)            # no money: refused
        self.assertFalse(TalentUnlock.objects.exists())
        wallet.topup(self.emp, 500)
        self.client.post(reverse("hire:talent_unlock", args=[self.cand.pk]))
        self.client.post(reverse("hire:talent_unlock", args=[self.cand.pk]))   # second time is free / no double charge
        self.assertEqual(wallet.wallet_for(self.emp).balance, Decimal("300"))
        self.assertEqual(TalentUnlock.objects.count(), 1)
        page = self.client.get(reverse("hire:talent_contact", args=[self.cand.pk])).content.decode()
        self.assertIn("c@t.t", page)
        self.assertIn("923001234567", page)
        self.assertTrue(Notification.objects.filter(recipient=self.cand, kind="talent_unlock").exists())

    def test_contact_page_needs_unlock_and_unlisting_hides(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get(reverse("hire:talent_contact", args=[self.cand.pk])).status_code, 404)
        wallet.topup(self.emp, 200)
        self.client.post(reverse("hire:talent_unlock", args=[self.cand.pk]))
        TalentProfile.objects.filter(user=self.cand).update(listed=False)
        self.assertEqual(self.client.get(reverse("hire:talent_contact", args=[self.cand.pk])).status_code, 404)

    def test_cannot_unlock_unlisted_or_blocked(self):
        wallet.topup(self.emp, 500)
        with self.assertRaises(services.HireError):
            services.unlock_talent(self.emp, self.nolist)
        from moderation.services import block_user
        block_user(self.cand, self.emp)
        self.client.force_login(self.emp)
        self.assertEqual(self.client.post(reverse("hire:talent_unlock", args=[self.cand.pk])).status_code, 404)
        self.assertEqual(wallet.wallet_for(self.emp).balance, Decimal("500"))

    def test_listing_requires_passed_test(self):
        u = mk("x@t.t", "X")
        self.client.force_login(u)
        self.client.post(reverse("hire:talent_me"), {"listed": "on", "availability": "any", "note": ""})
        self.assertFalse(TalentProfile.objects.get(user=u).listed)
        Attempt.objects.create(user=u, assessment=self.a, score=75, passed=True)
        self.client.post(reverse("hire:talent_me"), {"listed": "on", "availability": "any", "note": ""})
        self.assertTrue(TalentProfile.objects.get(user=u).listed)
