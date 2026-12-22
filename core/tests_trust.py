from datetime import date, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Experience, User
from careers.models import Job, Application, Service, ServiceRequest, Company
from proof.models import Assessment, Attempt, Question, TestSession
from trust import services as svc
from trust.models import ExperienceConfirmation, Review


def mk(email, name="A B"):
    f, _s, l = name.partition(" ")
    return User.objects.create_user(email=email, password="pw12345678", first_name=f, last_name=l or "X")


def exp(u, company="Acme Ltd", start=None, end=None):
    return Experience.objects.create(user=u, title="Dev", company=company, start_date=start or date.today() - timedelta(days=500),
                                     end_date=end, is_current=end is None)


class LiveTestTests(TestCase):
    def setUp(self):
        self.u = mk("t1@t.t", "Tia Lee")
        self.a = Assessment.objects.get(slug="php")
        self.client.force_login(self.u)

    def _start(self):
        r = self.client.get(reverse("proof:take", args=["php"]))
        self.assertEqual(r.status_code, 200)
        return TestSession.objects.get(user=self.u, finished=False)

    def _answers(self, s, ok=True):
        d = {"session": s.pk, "switches": 0}
        for q in Question.objects.filter(id__in=s.question_ids):
            d[f"q{q.id}"] = q.correct if ok else ("a" if q.correct != "a" else "b")
        return d

    def test_bank_has_new_skills(self):
        for slug in ("php", "laravel", "react", "excel", "javascript", "python"):
            self.assertTrue(Assessment.objects.filter(slug=slug).exists(), slug)

    def test_pass(self):
        s = self._start()
        self.assertEqual(len(s.question_ids), 8)
        self.client.post(reverse("proof:take", args=["php"]), self._answers(s))
        self.assertTrue(Attempt.objects.get(user=self.u).passed)

    def test_tab_switching_fails(self):
        s = self._start()
        d = self._answers(s)
        d["switches"] = 3
        r = self.client.post(reverse("proof:take", args=["php"]), d)
        self.assertFalse(Attempt.objects.get(user=self.u).passed)
        self.assertContains(r, "tab too many times")

    def test_late_submit_fails(self):
        s = self._start()
        TestSession.objects.filter(pk=s.pk).update(deadline=timezone.now() - timedelta(minutes=5))
        self.client.post(reverse("proof:take", args=["php"]), self._answers(s))
        self.assertFalse(Attempt.objects.get(user=self.u).passed)

    def test_wrong_session_ignored(self):
        self._start()
        r = self.client.post(reverse("proof:take", args=["php"]), {"session": 99999})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Attempt.objects.count(), 0)

    def test_session_resumes_same_questions(self):
        s = self._start()
        s2 = self._start()
        self.assertEqual(s.pk, s2.pk)


class ColleagueTests(TestCase):
    def setUp(self):
        self.o = mk("o@t.t", "Olu Ade")
        self.c1, self.c2, self.out = mk("c1@t.t", "Cy One"), mk("c2@t.t", "Cy Two"), mk("x@t.t", "Out Sider")
        self.e = exp(self.o)
        exp(self.c1)
        exp(self.c2)
        exp(self.out, company="Other Co")

    def test_eligibility(self):
        ids = {u.id for u in svc.eligible_colleagues(self.e)}
        self.assertEqual(ids, {self.c1.id, self.c2.id})

    def test_no_overlap_not_eligible(self):
        old = mk("old@t.t", "Old Timer")
        exp(old, start=date.today() - timedelta(days=3000), end=date.today() - timedelta(days=1500))
        self.assertNotIn(old.id, {u.id for u in svc.eligible_colleagues(self.e)})

    def test_flow_and_verified_threshold(self):
        self.client.force_login(self.o)
        self.client.post(reverse("trust:experience", args=[self.e.pk]), {"colleague": [self.c1.id, self.c2.id, self.out.id], "project": "Portal"})
        self.assertEqual(ExperienceConfirmation.objects.count(), 4)       # outsider ignored, 2 x (employment + project)
        self.assertFalse(svc.experience_status(self.e)["verified"])
        for c in (self.c1, self.c2):
            self.client.force_login(c)
            for conf in ExperienceConfirmation.objects.filter(colleague=c):
                self.client.post(reverse("trust:decide", args=[conf.pk]), {"action": "confirm"})
        st = svc.experience_status(self.e)
        self.assertTrue(st["verified"])
        self.assertEqual(len(st["projects"]), 2)
        self.client.force_login(self.o)
        self.assertContains(self.client.get(self.o.get_absolute_url()), "Verified by 2 colleagues")

    def test_outsider_cannot_decide_other_request(self):
        self.client.force_login(self.o)
        self.client.post(reverse("trust:experience", args=[self.e.pk]), {"colleague": [self.c1.id]})
        conf = ExperienceConfirmation.objects.first()
        self.client.force_login(self.c2)
        self.assertEqual(self.client.post(reverse("trust:decide", args=[conf.pk]), {"action": "confirm"}).status_code, 404)

    def test_only_owner_sees_request_page(self):
        self.client.force_login(self.c1)
        self.assertEqual(self.client.get(reverse("trust:experience", args=[self.e.pk])).status_code, 404)

    def test_decline_not_counted(self):
        self.client.force_login(self.o)
        self.client.post(reverse("trust:experience", args=[self.e.pk]), {"colleague": [self.c1.id]})
        conf = ExperienceConfirmation.objects.first()
        self.client.force_login(self.c1)
        self.client.post(reverse("trust:decide", args=[conf.pk]), {"action": "decline"})
        self.assertEqual(svc.experience_status(self.e)["count"], 0)


class ReviewAndScoreTests(TestCase):
    def setUp(self):
        self.p, self.cl = mk("prov@t.t", "Pro Vider"), mk("cli@t.t", "Cli Ent")
        self.svc = Service.objects.create(provider=self.p, title="Logo design", description="d", price_from=100)
        self.sr = ServiceRequest.objects.create(service=self.svc, client=self.cl, message="m", status="completed")

    def test_review_requires_engagement(self):
        stranger = mk("s@t.t", "Str Anger")
        r, err = svc.leave_review(stranger, "service", self.sr.id, self.p, 5)
        self.assertIsNone(r)
        self.assertTrue(err)

    def test_review_flow_and_unique(self):
        self.assertEqual(len(svc.pending_feedback(self.cl)), 1)
        r, err = svc.leave_review(self.cl, "service", self.sr.id, self.p, 5, "great")
        self.assertIsNotNone(r)
        self.assertEqual(len(svc.pending_feedback(self.cl)), 0)
        r2, err2 = svc.leave_review(self.cl, "service", self.sr.id, self.p, 1)
        self.assertIsNone(r2)

    def test_pending_requests_not_reviewable(self):
        ServiceRequest.objects.filter(pk=self.sr.pk).update(status="accepted")
        self.assertEqual(svc.pending_feedback(self.cl), [])

    def test_one_review_cannot_max_feedback(self):
        svc.leave_review(self.cl, "service", self.sr.id, self.p, 5)
        pts = [x for x in svc.reputation(self.p)["parts"] if x[0] == "feedback"][0][2]
        self.assertLess(pts, 10)

    def test_hidden_review_ignored(self):
        svc.leave_review(self.cl, "service", self.sr.id, self.p, 5)
        Review.objects.update(hidden=True)
        self.assertEqual(svc.feedback_summary(self.p)["n"], 0)

    def test_reputation_cannot_be_bought(self):
        before = svc.reputation(self.p)["score"]
        from growth.models import Boost
        from django.apps import apps
        for name in ("Tip", "Purchase", "Wallet", "Payout"):
            try:
                apps.get_model("creator", name)
            except LookupError:
                continue
        import inspect
        src = inspect.getsource(svc)
        for word in ("creator", "Wallet", "Tip", "Purchase", "Boost", "payment"):
            self.assertNotIn("import " + word, src)
            self.assertNotIn("from " + word.lower(), src.replace("from careers", "").replace("from collab", ""))
        self.assertEqual(before, svc.reputation(self.p)["score"])

    def test_pages_render(self):
        svc.leave_review(self.cl, "service", self.sr.id, self.p, 4, "ok")
        self.client.force_login(self.p)
        for name, args in (("trust:home", []), ("trust:score", [self.p.slug]), ("trust:requests", []), ("trust:feedback", [])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)
        self.assertContains(self.client.get(reverse("trust:score", args=[self.p.slug])), "cannot be bought")
        self.client.force_login(self.cl)
        self.assertEqual(self.client.get(reverse("trust:feedback")).status_code, 200)

    def test_profile_shows_score(self):
        self.client.force_login(self.cl)
        self.assertContains(self.client.get(self.p.get_absolute_url()), "Reputation")


class OtherEngagementTests(TestCase):
    def test_hire_and_collab_reviews(self):
        from collab.models import CollabProject, Member

        boss, dev, mate = mk("b@t.t", "Bo Ss"), mk("d@t.t", "De V"), mk("m@t.t", "Ma Te")
        job = Job.objects.create(poster=boss, title="Dev", description="d")
        ap = Application.objects.create(job=job, applicant=dev, status="hired")
        self.assertEqual([(k, p.id) for k, _r, p, _c in svc.pending_feedback(boss)], [("job", dev.id)])
        r, err = svc.leave_review(boss, "job", ap.id, dev, 5, "solid")
        self.assertIsNotNone(r)
        self.assertEqual(svc.pending_feedback(dev), [])          # the applicant cannot rate the poster here
        p = CollabProject.objects.create(owner=boss, title="Rocket", stage="launched")
        Member.objects.create(project=p, user=dev)
        Member.objects.create(project=p, user=mate)
        got = {pp.id for _k, _r, pp, _c in svc.pending_feedback(dev)}
        self.assertEqual(got, {boss.id, mate.id})
        p.stage = "building"
        p.save()
        self.assertEqual(svc.pending_feedback(dev), [])
