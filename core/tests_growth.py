from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Experience, Skill, User
from careers.models import Job
from feed.models import Post, PostView
from feed.services import for_you
from growth import services as svc
from growth.models import Boost, GapReport, InterviewSession
from network.models import Connection
from proof.models import Project


def mk(email, first, **kw):
    return User.objects.create_user(email=email, password="Pass@12345", first_name=first, last_name="T", **kw)


def skills(u, *names):
    for n in names:
        Skill.objects.create(user=u, name=n)


class SmartConnectionTests(TestCase):
    def setUp(self):
        self.me = mk("me@t.t", "Me")
        skills(self.me, "Python", "SQL")
        self.same = mk("same@t.t", "Same")
        skills(self.same, "Python", "SQL")
        self.none = mk("none@t.t", "None")
        skills(self.none, "Cooking")
        self.hirer = mk("hire@t.t", "Hirer")
        Job.objects.create(poster=self.hirer, title="Backend dev", description="x", skills="Python, Django")

    def test_relevant_people_ranked_with_reasons(self):
        rows = svc.smart_people(self.me)
        ids = [p.id for p, _s, _r in rows]
        self.assertIn(self.same.id, ids)
        self.assertIn(self.hirer.id, ids)
        self.assertNotIn(self.none.id, ids)  # irrelevant stranger: not suggested
        reasons = dict((p.id, r) for p, _s, r in rows)[self.same.id]
        self.assertTrue(any("Python" in r for r in reasons))

    def test_goal_from_gap_report_and_same_company(self):
        GapReport.objects.create(user=self.me, target="Dev", missing="Cooking", percent=10)
        self.assertIn(self.none.id, [p.id for p, _s, _r in svc.smart_people(self.me)])
        Experience.objects.create(user=self.me, title="a", company="Acme", start_date="2020-01-01", is_current=True)
        co = mk("co@t.t", "Co")
        Experience.objects.create(user=co, title="b", company="Acme", start_date="2021-01-01", is_current=True)
        rows = dict((p.id, r) for p, _s, r in svc.smart_people(self.me))
        self.assertTrue(any("Acme" in r for r in rows[co.id]))

    def test_connected_and_blocked_excluded_and_page_renders(self):
        Connection.objects.create(sender=self.me, receiver=self.same, status=Connection.ACCEPTED)
        self.assertNotIn(self.same.id, [p.id for p, _s, _r in svc.smart_people(self.me)])
        self.client.force_login(self.me)
        self.assertEqual(self.client.get(reverse("growth:people")).status_code, 200)
        self.assertEqual(self.client.get(reverse("network:index")).status_code, 200)


class GapTests(TestCase):
    def setUp(self):
        self.u = mk("g@t.t", "Gee")
        skills(self.u, "Python", "SQL")
        self.client.force_login(self.u)

    def test_gap_report_for_known_role(self):
        r = self.client.post(reverse("growth:gap"), {"target": "Python Developer"})
        rep = GapReport.objects.get()
        self.assertRedirects(r, reverse("growth:gap_detail", args=[rep.pk]))
        self.assertIn("Python", rep.matched_list)
        self.assertIn("Docker", rep.missing_list)
        self.assertTrue(0 < rep.percent < 100)
        self.assertContains(self.client.get(reverse("growth:gap_detail", args=[rep.pk])), "Docker")

    def test_gap_from_job_requirements_and_unknown_role(self):
        job = Job.objects.create(poster=self.u, title="Chef", description="x", skills="Cooking, Baking")
        self.client.post(reverse("growth:gap"), {"job": job.pk})
        self.assertEqual(GapReport.objects.get().missing_list, ["Cooking", "Baking"])
        r = self.client.post(reverse("growth:gap"), {"target": "zzzz qqqq"})
        self.assertContains(r, "could not work out")

    def test_reports_are_private(self):
        rep = GapReport.objects.create(user=self.u, target="x", percent=1)
        self.client.force_login(mk("o@t.t", "Other"))
        self.assertEqual(self.client.get(reverse("growth:gap_detail", args=[rep.pk])).status_code, 404)


class InterviewTests(TestCase):
    def setUp(self):
        self.u = mk("i@t.t", "Ivy")
        skills(self.u, "Python")
        self.client.force_login(self.u)

    def run_interview(self, answer):
        self.client.post(reverse("growth:interview"), {"role": "Python Developer"})
        s = InterviewSession.objects.get()
        self.assertEqual(s.answers.count(), 5)
        for _i in range(5):
            self.client.post(reverse("growth:interview_step", args=[s.pk]), {"answer": answer})
        s.refresh_from_db()
        return s

    def test_full_interview_and_scoring(self):
        good = ("In my last project I used Python and SQL to cut report time from 4 hours to 20 minutes. First I profiled the queries, "
                "then I decided to add indexes because the joins were the bottleneck. As a result the team could test changes daily. "
                "The alternative was caching, but I measured both and chose indexes to reduce risk.")
        s = self.run_interview(good)
        self.assertTrue(s.finished)
        self.assertGreater(s.overall, 55)
        self.assertContains(self.client.get(reverse("growth:interview_result", args=[s.pk])), "Python Developer")

    def test_weak_answers_score_lower(self):
        good = self.run_interview("First I used Python because the SQL was slow, then I measured results: 20 percent faster. As a result we shipped sooner, instead of caching.")
        InterviewSession.objects.all().delete()
        weak = self.run_interview("idk")
        self.assertLess(weak.overall, good.overall)

    def test_skip_and_empty(self):
        self.client.post(reverse("growth:interview"), {"role": "Python Developer"})
        s = InterviewSession.objects.get()
        r = self.client.post(reverse("growth:interview_step", args=[s.pk]), {"answer": ""})
        self.assertContains(r, "Write your answer first")
        self.client.post(reverse("growth:interview_step", args=[s.pk]), {"skip": "1"})
        self.assertEqual(s.answers.filter(answered=True).count(), 1)

    def test_sessions_are_private(self):
        s = InterviewSession.objects.create(user=self.u, role="x")
        self.client.force_login(mk("o@t.t", "Other"))
        self.assertEqual(self.client.get(reverse("growth:interview_step", args=[s.pk])).status_code, 404)


class GithubTests(TestCase):
    def setUp(self):
        self.u = mk("gh@t.t", "Hub")
        self.client.force_login(self.u)

    def test_parse(self):
        self.assertEqual(svc.parse_github("https://github.com/octocat/hello-world.git"), ("octocat", "hello-world"))
        self.assertEqual(svc.parse_github("octocat"), ("octocat", None))
        for bad in ("", "../etc/passwd", "a/b/c/d", "bad user"):
            with self.assertRaises(svc.GithubError):
                svc.parse_github(bad)

    REPO = {"full_name": "octocat/hello", "name": "hello", "html_url": "https://github.com/octocat/hello", "description": "Hi",
            "language": "Python", "topics": ["api"], "stargazers_count": 7, "forks_count": 1}

    def test_list_and_import_refetches_data(self):
        with mock.patch.object(svc, "_gh_get", return_value=[dict(self.REPO), dict(self.REPO, name="fork", full_name="octocat/fork", fork=True)]):
            r = self.client.post(reverse("growth:github"), {"action": "lookup", "q": "octocat"})
        self.assertContains(r, "hello")
        self.assertNotContains(r, "octocat/fork")
        with mock.patch.object(svc, "_gh_get", return_value=self.REPO):
            self.client.post(reverse("growth:github"), {"action": "import", "repo": ["octocat/hello", "evil/../x"]})
            self.client.post(reverse("growth:github"), {"action": "import", "repo": ["octocat/hello"]})  # duplicate
        p = Project.objects.get()
        self.assertEqual((p.title, p.url, p.skills), ("hello", "https://github.com/octocat/hello", "Python, api"))
        self.assertIn("7 stars", p.description)

    def test_github_error_is_shown(self):
        with mock.patch.object(svc, "_gh_get", side_effect=svc.GithubError("GitHub user or repository not found.")):
            self.assertContains(self.client.post(reverse("growth:github"), {"action": "lookup", "q": "nobody"}), "not found")


class WhatsAppTests(TestCase):
    def setUp(self):
        self.a, self.b = mk("a@t.t", "Ann"), mk("b@t.t", "Bob", country="PK")

    def test_normalize_and_links(self):
        self.assertEqual(svc.normalize_whatsapp("0300 1234567", "PK"), "+923001234567")
        self.assertEqual(svc.normalize_whatsapp("+92 300-1234567"), "+923001234567")
        self.assertIsNone(svc.normalize_whatsapp("12345"))
        self.assertEqual(svc.normalize_whatsapp(""), "")
        self.assertEqual(svc.wa_link("+923001234567", "Hi there"), "https://wa.me/923001234567?text=Hi%20there")

    def test_visibility_rules(self):
        self.b.whatsapp = "+923001234567"
        self.b.save()
        self.assertFalse(svc.can_see_whatsapp(self.a, self.b))  # default: connections only
        Connection.objects.create(sender=self.a, receiver=self.b, status=Connection.ACCEPTED)
        self.assertTrue(svc.can_see_whatsapp(self.a, self.b))
        self.b.whatsapp_visibility = "hidden"
        self.assertFalse(svc.can_see_whatsapp(self.a, self.b))
        self.b.whatsapp_visibility = "everyone"
        self.assertTrue(svc.can_see_whatsapp(mk("c@t.t", "Cy"), self.b))

    def test_profile_button_and_privacy_form(self):
        self.b.whatsapp, self.b.whatsapp_visibility = "+923001234567", "everyone"
        self.b.save()
        self.client.force_login(self.a)
        self.assertContains(self.client.get(self.b.get_absolute_url()), "wa.me/923001234567")
        self.client.force_login(self.b)
        base = {"message_privacy": "everyone", "profile_visibility": "everyone", "whatsapp_visibility": "connections"}
        self.assertContains(self.client.post(reverse("accounts:privacy"), {**base, "whatsapp": "abc"}), "international format")
        self.client.post(reverse("accounts:privacy"), {**base, "whatsapp": "0311 2345678", "searchable": "on"})
        self.b.refresh_from_db()
        self.assertEqual(self.b.whatsapp, "+923112345678")

    def test_invite_page(self):
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse("growth:invite")), "wa.me/?text=")


class BoostTests(TestCase):
    def setUp(self):
        self.a, self.b = mk("a@t.t", "Ann"), mk("b@t.t", "Bob")
        skills(self.b, "Python")
        self.post = Post.objects.create(author=self.a, body="Hello world, no skills here")
        self.client.force_login(self.a)

    def boost(self, post=None):
        return self.client.post(reverse("growth:boost", args=[(post or self.post).pk]))

    def test_boost_creates_and_blocks_duplicate(self):
        self.boost()
        self.assertEqual(Boost.objects.count(), 1)
        self.assertTrue(Boost.objects.get().is_active)
        self.boost()
        self.assertEqual(Boost.objects.count(), 1)

    def test_monthly_quota(self):
        for i in range(3):
            self.boost(Post.objects.create(author=self.a, body=f"p{i}"))
        self.assertEqual(svc.boosts_left(self.a), 0)
        self.boost(Post.objects.create(author=self.a, body="p4"))
        self.assertEqual(Boost.objects.count(), 3)

    def test_only_own_old_or_removed_posts(self):
        other = Post.objects.create(author=self.b, body="theirs")
        self.boost(other)
        old = Post.objects.create(author=self.a, body="old")
        Post.objects.filter(pk=old.pk).update(created=timezone.now() - timedelta(days=9))
        self.boost(Post.objects.get(pk=old.pk))
        hidden = Post.objects.create(author=self.a, body="bad", mod_state="removed")
        self.boost(hidden)
        self.assertEqual(Boost.objects.count(), 0)

    def test_boosted_post_reaches_beyond_network(self):
        # b has no connection to a and no skill match: not in b's For you...
        self.assertNotIn(self.post.id, [p.id for p in for_you(self.b)])
        self.boost()
        self.assertIn(self.post.id, [p.id for p in for_you(self.b)])
        # ...and the badge shows
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("feed:home")), "Boosted")

    def test_expired_boost_has_no_effect_and_stats(self):
        b = Boost.objects.create(post=self.post, user=self.a, starts=timezone.now() - timedelta(hours=60), ends=timezone.now() - timedelta(hours=12))
        self.assertNotIn(self.post.id, [p.id for p in for_you(self.b)])
        PostView.objects.create(post=self.post, viewer=self.b)
        PostView.objects.filter(post=self.post).update(created=timezone.now() - timedelta(hours=30))
        st = svc.boost_stats(b)
        self.assertEqual((st["imp"], st["reach"]), (1, 1))
        self.assertEqual(self.client.get(reverse("growth:boosts")).status_code, 200)

    def test_hub_pages_render(self):
        for name in ("home", "gap", "interview", "github", "boosts", "invite", "people"):
            self.assertEqual(self.client.get(reverse(f"growth:{name}")).status_code, 200, name)
