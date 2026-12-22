import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from blue import services as bsvc
from blue.models import BlueJob, BlueProfile
from careers.models import Application, Job
from creator import services as wallet
from hire import services as hsvc
from hire.models import ResultHire
from mentor import services as msvc
from mentor.models import Booking, MentorProfile
from proof.models import Assessment

U = get_user_model()


def mk(email, first="A", last="B"):
    return U.objects.create_user(email=email, password="x12345678", first_name=first, last_name=last)


def bal(u):
    return wallet.wallet_for(u).balance


class Passport(TestCase):
    def setUp(self):
        self.a, self.b = mk("a@t.t", "Ann", "One"), mk("b@t.t", "Bob", "Two")

    def test_private_until_public(self):
        url = reverse("trust:passport", args=[self.a.slug])
        self.assertEqual(self.client.get(url).status_code, 404)           # anonymous
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(url).status_code, 404)           # other member
        self.client.force_login(self.a)
        self.assertContains(self.client.get(url), "Skill Passport")       # owner
        self.client.post(reverse("trust:passport_settings"), {"public": "on", "show_gigs": "on"})
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 200)           # public link works without login

    def test_gap_plan(self):
        job = Job.objects.create(poster=self.b, title="Django dev", description="x", skills="Django, Docker")
        Assessment.objects.create(slug="docker", title="Docker test", skill_name="Docker")
        MentorProfile.objects.create(user=self.b, headline="h", topics="Docker, K8s", price=1000)
        self.client.force_login(self.a)
        r = self.client.get(reverse("trust:gap", args=[job.pk]))
        self.assertContains(r, "Missing: Docker")
        self.assertContains(r, "Docker test")
        self.assertContains(r, "Bob Two")


class Mentor(TestCase):
    def setUp(self):
        self.m, self.s = mk("m@t.t", "Mia", "Mentor"), mk("s@t.t", "Sam", "Student")
        self.mp = MentorProfile.objects.create(user=self.m, headline="Django", topics="Django", price=1000)
        wallet.topup(self.s, 5000)
        self.when = timezone.now() + timedelta(days=2)

    def book(self):
        return msvc.request_session(self.mp, self.s, "Career", "", self.when)

    def test_escrow_and_payout_with_fee(self):
        b = self.book()
        self.assertEqual(bal(self.s), Decimal("4000"))
        msvc.accept(b, self.m, "https://meet.google.com/x")
        Booking.objects.filter(pk=b.pk).update(when=timezone.now() - timedelta(hours=1))
        msvc.complete(b, self.s)
        self.assertEqual(bal(self.m), Decimal("900.00"))                  # 10% fee
        msvc.rate(b, self.s, 5, "great")
        self.assertEqual(self.mp.rating(), (5.0, 1))

    def test_decline_and_cancel_refund(self):
        b = self.book()
        msvc.decline(b, self.m)
        self.assertEqual(bal(self.s), Decimal("5000"))
        b2 = self.book()
        msvc.cancel(b2, self.s)
        self.assertEqual(bal(self.s), Decimal("5000"))

    def test_rules(self):
        with self.assertRaises(msvc.MentorError):
            msvc.request_session(self.mp, self.m, "x", "", self.when)       # own profile
        with self.assertRaises(msvc.MentorError):
            msvc.request_session(self.mp, self.s, "x", "", timezone.now())  # too soon
        poor = mk("p@t.t")
        with self.assertRaises(msvc.MentorError):
            msvc.request_session(self.mp, poor, "x", "", self.when)         # no money

    def test_late_cancel_blocked_and_auto_settle(self):
        b = self.book()
        msvc.accept(b, self.m, "https://x.y")
        Booking.objects.filter(pk=b.pk).update(when=timezone.now() + timedelta(hours=2))
        with self.assertRaises(msvc.MentorError):
            msvc.cancel(b, self.s)
        Booking.objects.filter(pk=b.pk).update(when=timezone.now() - timedelta(days=4))
        self.assertEqual(msvc.settle_overdue(), 1)
        self.assertEqual(bal(self.m), Decimal("900.00"))

    def test_pages(self):
        self.client.force_login(self.s)
        self.assertContains(self.client.get(reverse("mentor:list")), "Mia Mentor")
        self.assertContains(self.client.get(reverse("mentor:detail", args=[self.m.pk])), "Request a session")


class PayPerResult(TestCase):
    def setUp(self):
        self.e, self.c = mk("e@t.t", "Emp", "Loyer"), mk("c@t.t", "Can", "Didate")
        self.job = Job.objects.create(poster=self.e, title="Dev", description="x")
        self.app = Application.objects.create(job=self.job, applicant=self.c)
        wallet.topup(self.e, 10000)

    def offer(self):
        return hsvc.result_offer(self.e, self.c, self.job, "Dev", 50000, 30)

    def test_fee_charged_only_if_hire_sticks(self):
        r = self.offer()
        self.assertEqual(r.fee, Decimal("4000.00"))                       # 8% of 50,000
        self.assertEqual(bal(self.e), Decimal("10000"))                   # nothing locked before the candidate joins
        hsvc.result_accept(r, self.c)
        self.assertEqual(bal(self.e), Decimal("6000.00"))
        self.assertEqual(hsvc.settle_results(), 0)                        # too early
        r.refresh_from_db(); r.started = timezone.now() - timedelta(days=31); r.save()
        self.assertEqual(hsvc.settle_results(), 1)
        r.refresh_from_db()
        self.assertEqual(r.status, "released")
        self.assertEqual(bal(self.e), Decimal("6000.00"))                 # fee kept by ProNet

    def test_candidate_leaves_refunds(self):
        r = self.offer(); hsvc.result_accept(r, self.c)
        hsvc.result_left_by_candidate(r, self.c)
        self.assertEqual(bal(self.e), Decimal("10000.00"))

    def test_employer_report_unanswered_refunds_after_grace(self):
        r = self.offer(); hsvc.result_accept(r, self.c)
        hsvc.result_report_left(r, self.e, "gone")
        self.assertEqual(hsvc.settle_results(), 0)
        r.refresh_from_db(); r.report_at = timezone.now() - timedelta(days=4); r.save()
        self.assertEqual(hsvc.settle_results(), 1)
        self.assertEqual(bal(self.e), Decimal("10000.00"))

    def test_contest_then_staff_decides(self):
        r = self.offer(); hsvc.result_accept(r, self.c)
        hsvc.result_report_left(r, self.e, "gone")
        hsvc.result_contest(r, self.c, "still here")
        staff = mk("st@t.t")
        hsvc.result_resolve(r, staff, success=True)
        r.refresh_from_db()
        self.assertEqual((r.status, bal(self.e)), ("released", Decimal("6000.00")))

    def test_guards(self):
        r = self.offer()
        with self.assertRaises(hsvc.HireError):
            hsvc.result_offer(self.e, self.c, self.job, "Dev", 50000, 30)  # duplicate open offer
        with self.assertRaises(hsvc.HireError):
            hsvc.result_accept(r, self.e)                                  # only the candidate can confirm
        poor = mk("po@t.t")
        j2 = Job.objects.create(poster=poor, title="X", description="x")
        r2 = hsvc.result_offer(poor, self.c, j2, "X", 50000, 30)
        with self.assertRaises(hsvc.HireError):
            hsvc.result_accept(r2, self.c)                                 # employer cannot pay

    def test_pages(self):
        self.client.force_login(self.e)
        self.assertEqual(self.client.get(reverse("hire:result_new", args=[self.app.pk])).status_code, 200)
        r = self.client.post(reverse("hire:result_new", args=[self.app.pk]), {"position": "Dev", "salary": 50000, "hold": 30})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(ResultHire.objects.count(), 1)
        self.client.force_login(mk("z@t.t"))
        self.assertEqual(self.client.get(ResultHire.objects.get().get_absolute_url()).status_code, 404)


class BlueCollar(TestCase):
    def test_phone_and_trade(self):
        self.assertEqual(bsvc.clean_phone("0300-1234567"), "923001234567")
        self.assertEqual(bsvc.clean_phone("+92 300 1234567"), "923001234567")
        self.assertEqual(bsvc.guess_trade("Electrician"), "electrician")
        self.assertEqual(bsvc.guess_trade("ڈرائیور"), "driver")

    def test_whatsapp_bot(self):
        self.assertIn("Welcome", bsvc.handle_incoming("923001234567", "Ali", "hi"))
        r = bsvc.handle_incoming("923001234567", "Ali", "electrician, Karachi, 5, 40000")
        self.assertIn("saved", r)
        p = BlueProfile.objects.get()
        self.assertEqual((p.trade, p.city, p.years, p.expected_salary, p.source), ("electrician", "Karachi", 5, 40000, "whatsapp"))
        owner = mk("o@t.t")
        BlueJob.objects.create(poster=owner, title="Need electrician", trade="electrician", city="Karachi", phone="923111111111", salary_min=35000)
        self.assertIn("Need electrician", bsvc.handle_incoming("923001234567", "Ali", "jobs electrician karachi"))
        self.assertIn("No open jobs", bsvc.handle_incoming("923001234567", "Ali", "jobs plumber lahore"))

    @override_settings(WHATSAPP_VERIFY_TOKEN="tok", WHATSAPP_APP_SECRET="")
    def test_webhook(self):
        u = reverse("blue:webhook")
        self.assertEqual(self.client.get(u, {"hub.mode": "subscribe", "hub.verify_token": "tok", "hub.challenge": "123"}).content, b"123")
        self.assertEqual(self.client.get(u, {"hub.mode": "subscribe", "hub.verify_token": "bad", "hub.challenge": "1"}).status_code, 403)
        body = {"entry": [{"changes": [{"value": {"contacts": [{"wa_id": "923009999999", "profile": {"name": "Usman"}}],
                "messages": [{"from": "923009999999", "type": "text", "text": {"body": "driver, Lahore, 3, 30000"}}]}}]}]}
        self.assertEqual(self.client.post(u, json.dumps(body), content_type="application/json").status_code, 200)
        self.assertEqual(BlueProfile.objects.get(phone="923009999999").name, "Usman")

    @override_settings(WHATSAPP_APP_SECRET="s3cret")
    def test_webhook_signature_required(self):
        self.assertEqual(self.client.post(reverse("blue:webhook"), "{}", content_type="application/json").status_code, 403)

    def test_web_profile_and_apply_link(self):
        u, owner = mk("w@t.t", "Wasim", "Worker"), mk("o2@t.t")
        job = BlueJob.objects.create(poster=owner, title="Driver needed", trade="driver", city="Karachi", phone="923111111111")
        self.client.force_login(u)
        r = self.client.post(reverse("blue:me"), {"name": "Wasim", "phone": "0300 1112222", "trade": "driver", "city": "Karachi", "years": 4, "available": "on", "consent": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(BlueProfile.objects.get(user=u).phone, "923001112222")
        self.assertContains(self.client.get(job.get_absolute_url()), "https://wa.me/923111111111")
        self.assertContains(self.client.get(reverse("blue:workers")), "Wasim")
