from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import Skill, User
from ai.models import AIRun
from careers.models import Application, Job
from collab.models import CollabProject, JoinRequest, Member
from creator import services as wallet
from creator.models import Product
from network.models import Connection
from proof.models import Assessment, Attempt, Challenge, Endorsement, Submission
from proof.seed import seed as seed_tests
from proof.models import Question


def mk(email, **kw):
    return User.objects.create_user(email=email, password="x12345678", first_name=email.split("@")[0].title(), last_name="T", **kw)


class Phase3Base(TestCase):
    def setUp(self):
        self.a, self.b = mk("alice@t.co"), mk("bob@t.co")
        seed_tests(Assessment, Question)
        self.client.force_login(self.a)


class CareersTests(Phase3Base):
    def test_apply_and_status(self):
        job = Job.objects.create(poster=self.b, title="Dev", skills="Python, SQL", description="x")
        Skill.objects.create(user=self.a, name="Python")
        r = self.client.get(reverse("careers:job", args=[job.pk]))
        self.assertContains(r, "50%")
        self.client.post(reverse("careers:job", args=[job.pk]), {"cover_letter": "hi", "proposed_rate": ""})
        app = Application.objects.get(job=job, applicant=self.a)
        self.client.force_login(self.b)
        self.client.post(reverse("careers:application_status", args=[app.pk]), {"status": "hired"})
        app.refresh_from_db()
        self.assertEqual(app.status, "hired")
        self.assertEqual(self.a.notifications.filter(kind="application_status").count(), 1)

    def test_only_poster_sees_applicants(self):
        job = Job.objects.create(poster=self.b, title="Dev", description="x")
        self.assertEqual(self.client.get(reverse("careers:applicants", args=[job.pk])).status_code, 404)


class ProofTests(Phase3Base):
    def _live(self, a, right=True):
        """Start a live session (GET) and answer exactly the questions drawn for it."""
        from proof.models import Question, TestSession

        self.client.get(reverse("proof:take", args=[a.slug]))
        sess = TestSession.objects.filter(user=self.a, assessment=a, finished=False).first()
        data = {"session": sess.pk, "switches": 0}
        for q in Question.objects.filter(id__in=sess.question_ids):
            data[f"q{q.id}"] = q.correct if right else "z"
        return self.client.post(reverse("proof:take", args=[a.slug]), data)

    def test_pass_gives_badge_and_fail_cooldown(self):
        a = Assessment.objects.get(slug="python")
        self.assertContains(self._live(a, False), "Not passed")
        self.assertContains(self.client.get(reverse("proof:take", args=[a.slug])), "retake")
        Attempt.objects.all().delete()
        self.assertContains(self._live(a), "100%")
        self.assertContains(self.client.get(self.a.get_absolute_url()), "Verified skills")

    def test_endorse_requires_connection(self):
        sk = Skill.objects.create(user=self.b, name="Go")
        self.client.post(reverse("proof:endorse", args=[sk.pk]))
        self.assertEqual(Endorsement.objects.count(), 0)
        Connection.objects.create(sender=self.a, receiver=self.b, status="accepted")
        self.client.post(reverse("proof:endorse", args=[sk.pk]))
        self.assertEqual(Endorsement.objects.count(), 1)
        self.client.post(reverse("proof:endorse", args=[sk.pk]))
        self.assertEqual(Endorsement.objects.count(), 0)

    def test_challenge_review(self):
        ch = Challenge.objects.create(creator=self.b, title="T", brief="b", skill_name="Rust")
        self.client.post(reverse("proof:challenge", args=[ch.pk]), {"link": "https://x.co/a", "notes": ""})
        s = Submission.objects.get()
        self.client.post(reverse("proof:review", args=[s.pk]), {"status": "approved"})  # not owner
        s.refresh_from_db()
        self.assertEqual(s.status, "submitted")
        self.client.force_login(self.b)
        self.client.post(reverse("proof:review", args=[s.pk]), {"status": "approved"})
        s.refresh_from_db()
        self.assertEqual(s.status, "approved")


class CollabTests(Phase3Base):
    def test_join_flow(self):
        self.client.force_login(self.b)
        self.client.post(reverse("collab:new"), {"title": "Startup", "stage": "idea", "pitch": "p", "description": "", "looking_for": "dev", "is_open": "on"})
        p = CollabProject.objects.get()
        self.client.force_login(self.a)
        self.client.post(reverse("collab:detail", args=[p.pk]), {"message": "let me in"})
        req = JoinRequest.objects.get()
        self.client.post(reverse("collab:decide", args=[req.pk]), {"decision": "accept"})  # not owner
        self.assertFalse(Member.objects.filter(project=p, user=self.a).exists())
        self.client.force_login(self.b)
        self.client.post(reverse("collab:decide", args=[req.pk]), {"decision": "accept"})
        self.assertTrue(Member.objects.filter(project=p, user=self.a).exists())
        self.client.force_login(self.a)
        self.client.post(reverse("collab:task_add", args=[p.pk]), {"title": "do it"})
        self.assertContains(self.client.get(reverse("collab:detail", args=[p.pk])), "do it")


class CreatorTests(Phase3Base):
    def test_buy_splits_fee(self):
        pr = Product.objects.create(seller=self.b, title="G", summary="s", content="SECRET", price=Decimal("100"))
        self.assertNotContains(self.client.get(pr.get_absolute_url()), "SECRET")
        self.client.post(reverse("creator:buy", args=[pr.pk]))
        self.assertEqual(wallet.wallet_for(self.a).balance, 0)  # nothing bought: no balance
        wallet.topup(self.a, 300)
        self.client.post(reverse("creator:buy", args=[pr.pk]))
        self.assertEqual(wallet.wallet_for(self.a).balance, Decimal("200"))
        self.assertEqual(wallet.wallet_for(self.b).balance, Decimal("90.00"))
        self.assertContains(self.client.get(pr.get_absolute_url()), "SECRET")
        self.client.post(reverse("creator:buy", args=[pr.pk]))  # no double charge
        self.assertEqual(wallet.wallet_for(self.a).balance, Decimal("200"))

    def test_tip_and_payout(self):
        wallet.topup(self.a, 1000)
        self.client.post(reverse("creator:tip", args=[self.b.pk]), {"amount": "100"})
        self.assertEqual(wallet.wallet_for(self.b).balance, Decimal("90.00"))
        self.client.post(reverse("creator:tip", args=[self.a.pk]), {"amount": "5"})  # self tip rejected
        self.assertEqual(wallet.wallet_for(self.a).balance, Decimal("900"))
        with self.assertRaises(wallet.WalletError):
            wallet.request_payout(self.b, 80, "Bank", "x")  # below minimum / balance
        wallet.topup(self.b, 1000)
        wallet.request_payout(self.b, 500, "Bank", "acct")
        self.assertEqual(wallet.wallet_for(self.b).balance, Decimal("590.00"))

    def test_cannot_overspend(self):
        with self.assertRaises(wallet.WalletError):
            wallet.send_tip(self.a, self.b, 10)


class AITests(Phase3Base):
    def test_fallback_works_without_key(self):
        for slug in ("profile_review", "headline", "about", "roadmap", "business_plan", "coach", "cover_letter", "job_match"):
            r = self.client.post(reverse("ai:tool", args=[slug]), {"text": "goal"})
            self.assertEqual(r.status_code, 200, slug)
        self.assertEqual(AIRun.objects.count(), 8)
        self.assertFalse(AIRun.objects.filter(used_api=True).exists())


class ProviderTests(TestCase):
    def test_provider_order_and_fallback(self):
        import os
        from unittest import mock
        from ai import provider
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(provider.api_enabled())
            self.assertIsNone(provider.complete("s", "p"))
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "k"}, clear=True), mock.patch.object(provider, "_post", return_value={"choices": [{"message": {"content": " hello "}}]}):
            self.assertEqual(provider.complete("s", "p"), "hello")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}, clear=True), mock.patch.object(provider, "_post", side_effect=OSError):
            self.assertIsNone(provider.complete("s", "p"))


class CompanyTreeTests(Phase3Base):
    def test_key_normalization(self):
        from accounts.companies import company_key
        self.assertEqual(company_key("ABC"), company_key(" abc Pvt. Ltd."))
        self.assertEqual(company_key("ABC (Pvt) Limited"), "abc")
        self.assertNotEqual(company_key("ABC"), company_key("ABD"))

    def test_colleagues_notified_and_tree(self):
        from datetime import date
        from accounts.models import Experience
        c = mk("carol@t.co")
        Experience.objects.create(user=self.b, title="Manager", company="ABC Pvt Ltd", start_date=date(2020, 1, 1), is_current=True)
        Experience.objects.create(user=c, title="Developer", company="Other Co", start_date=date(2020, 1, 1), is_current=True)
        r = self.client.post(reverse("accounts:section_add", args=["experience"]),
                             {"title": "Senior Dev", "company": "abc", "start_date": "2022-01-01", "is_current": "on"})
        self.assertEqual(r.status_code, 302)
        n = self.b.notifications.get(kind="colleague_joined")
        self.assertIn("abc", n.text)
        self.assertEqual(c.notifications.count(), 0)  # doosri company ko nahi
        self.assertEqual(self.a.notifications.count(), 0)  # khud ko nahi
        r = self.client.get(n.url)
        self.assertContains(r, "Leadership" if False else "Management")
        self.assertContains(r, "Senior &amp; Leads")
        # edit without changing company -> no duplicate notification
        e = Experience.objects.get(user=self.a)
        self.client.post(reverse("accounts:section_edit", args=["experience", e.pk]),
                         {"title": "Senior Dev II", "company": "ABC", "start_date": "2022-01-01", "is_current": "on"})
        self.assertEqual(self.b.notifications.filter(kind="colleague_joined").count(), 1)

    def test_past_employee_gets_alumni_kind_and_directory(self):
        from datetime import date
        from accounts.models import Experience
        Experience.objects.create(user=self.b, title="Dev", company="ABC", start_date=date(2020, 1, 1), is_current=True)
        self.client.post(reverse("accounts:section_add", args=["experience"]),
                         {"title": "Intern", "company": "ABC", "start_date": "2018-01-01", "end_date": "2019-01-01"})
        self.assertEqual(self.b.notifications.get().kind, "colleague_past")
        self.assertContains(self.client.get(reverse("accounts:companies")), "ABC")
        self.assertEqual(self.client.get(reverse("accounts:company_tree", args=["nope"])).status_code, 404)


class FeedRelevanceTests(Phase3Base):
    def test_for_you_ranks_skill_posts_and_company_pages(self):
        from careers.models import Company
        from feed.models import Post
        c = mk("carol@t.co")
        Skill.objects.create(user=self.a, name="Python")
        Skill.objects.create(user=self.a, name="C++")
        p1 = Post.objects.create(author=self.b, body="Learning PYTHON generators today #python")
        p2 = Post.objects.create(author=self.b, body="Lunch was nice")
        p3 = Post.objects.create(author=c, body="Anyone using c++ templates?")
        r = self.client.get(reverse("feed:home"))
        ids = [p.id for p in r.context["posts"]]
        self.assertIn(p1.id, ids)
        self.assertIn(p3.id, ids)
        self.assertNotIn(p2.id, ids)  # na skill, na network
        self.assertContains(r, "Matches your skills")
        # company page post reaches followers only
        co = Company.objects.create(owner=c, name="Acme")
        pc = Post.objects.create(author=c, company=co, body="Big news")
        self.assertNotIn(pc.id, [p.id for p in self.client.get(reverse("feed:home")).context["posts"]])
        co.followers.add(self.a)
        self.assertIn(pc.id, [p.id for p in self.client.get(reverse("feed:home")).context["posts"]])
        self.assertContains(self.client.get(reverse("feed:home") + "?scope=connections"), "Acme")

    def test_company_page_post_only_owner(self):
        from careers.models import Company
        from feed.models import Post
        co = Company.objects.create(owner=self.b, name="Beta")
        self.client.post(reverse("careers:company_post", args=[co.slug]), {"body": "hack"})
        self.assertEqual(Post.objects.count(), 0)
        self.client.force_login(self.b)
        self.client.post(reverse("careers:company_post", args=[co.slug]), {"body": "Hello followers"})
        self.assertEqual(Post.objects.get().company_id, co.pk)
        self.assertContains(self.client.get(co.get_absolute_url()), "Hello followers")
