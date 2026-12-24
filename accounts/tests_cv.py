import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Education, Experience, Skill

U = get_user_model()


class CVTests(TestCase):
    def setUp(self):
        self.u = U.objects.create_user(email="cv@t.com", password="x12345678", first_name="Ali", last_name="Khan", headline="Django developer", about="<p>I build web apps.</p>")
        Experience.objects.create(user=self.u, title="Dev", company="Acme", start_date=datetime.date(2020, 1, 1), is_current=True, description="Built stuff & more")
        Education.objects.create(user=self.u, school="DIHE", degree="BS", field_of_study="CS", start_year=2013, end_year=2017)
        Skill.objects.create(user=self.u, name="Python")
        self.client.force_login(self.u)

    def test_page_and_preview(self):
        r = self.client.get(reverse("accounts:cv"))
        self.assertContains(r, "Ali Khan")
        self.assertContains(r, "I build web apps.")
        self.assertContains(r, "Acme")

    def test_sections_can_be_switched_off(self):
        r = self.client.get(reverse("accounts:cv"), {"go": 1, "s_skills": 1, "template": "classic", "accent": "teal"})
        self.assertNotContains(r, "Acme")
        self.assertContains(r, "Python")
        self.assertContains(r, "cv-classic")

    def test_pdf_download(self):
        r = self.client.get(reverse("accounts:cv_pdf"), {"go": 1, "s_summary": 1, "s_experience": 1, "s_education": 1, "s_skills": 1, "photo": 1, "headline": "Own <b>headline</b> & co", "template": "modern"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn("attachment", r["Content-Disposition"])
        for t in ("classic", "minimal"):
            self.assertTrue(self.client.get(reverse("accounts:cv_pdf"), {"template": t}).content.startswith(b"%PDF"))

    def test_urdu_text_does_not_crash(self):
        self.u.headline = "ڈویلپر"; self.u.save()
        self.assertEqual(self.client.get(reverse("accounts:cv_pdf")).status_code, 200)

    def test_login_required_and_bad_params(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("accounts:cv")).status_code, 302)
        self.assertEqual(self.client.get(reverse("accounts:cv_pdf")).status_code, 302)
        self.client.force_login(self.u)
        self.assertEqual(self.client.get(reverse("accounts:cv_pdf"), {"template": "../x", "accent": "zzz"}).status_code, 200)

    def test_profile_has_button(self):
        self.assertContains(self.client.get(self.u.get_absolute_url()), reverse("accounts:cv"))


class CVModuleTests(TestCase):
    def setUp(self):
        from careers.models import Job

        self.hr = U.objects.create_user(email="hr@t.com", password="x12345678", first_name="Hira", last_name="HR")
        self.dev = U.objects.create_user(email="dev@t.com", password="x12345678", first_name="Dev", last_name="One", location="Karachi", headline="Python developer")
        self.weak = U.objects.create_user(email="weak@t.com", password="x12345678", first_name="Weak", last_name="Fit", location="Lahore", headline="Chef")
        for u, sk in ((self.dev, ["Python", "Django"]), (self.weak, ["Cooking"])):
            for n in sk:
                Skill.objects.create(user=u, name=n)
        self.job = Job.objects.create(poster=self.hr, title="Python Developer", description="x", skills="Python, Django, SQL", location="Karachi")

    def save_cv(self, user, publish=True, **extra):
        self.client.force_login(user)
        data = {"s_summary": 1, "s_skills": 1, "s_experience": 1, "target_role": "Python Developer", "languages": "English, Urdu", **extra}
        r = self.client.post(reverse("accounts:cv_save"), data)
        self.assertEqual(r.status_code, 302)
        if publish:
            self.client.post(reverse("accounts:cv_publish"))

    def test_save_reloads_and_extras_show(self):
        self.save_cv(self.dev, publish=False, s_extras=1, achievements="Won a hackathon")
        r = self.client.get(reverse("accounts:cv"))
        self.assertContains(r, "Won a hackathon")
        self.assertContains(r, "English, Urdu")
        self.assertTrue(self.client.get(reverse("accounts:cv_pdf")).content.startswith(b"%PDF"))

    def test_only_published_cvs_are_recommended_and_ranked(self):
        self.save_cv(self.weak, publish=False)
        self.save_cv(self.dev)
        self.client.force_login(self.hr)
        r = self.client.get(reverse("careers:candidates", args=[self.job.pk]))
        self.assertContains(r, "Dev One")
        self.assertNotContains(r, "Weak Fit")

    def test_boost_ranks_higher_and_free_then_paid(self):
        from accounts import cvboost
        from creator.services import wallet_for

        mid = U.objects.create_user(email="mid@t.com", password="x12345678", first_name="Mid", last_name="Fit", location="Karachi", headline="Python developer")
        Skill.objects.create(user=mid, name="Python")
        self.save_cv(self.dev)
        self.save_cv(mid)
        self.client.force_login(self.hr)
        rows = cvboost.candidates(self.job, self.hr)
        self.assertEqual([r["u"] for r in rows][0], self.dev)
        self.client.force_login(mid)
        self.client.post(reverse("accounts:cv_boost"))               # free one
        self.assertTrue(cvboost.active(mid))
        rows = cvboost.candidates(self.job, self.hr)
        self.assertTrue(rows[0]["boosted"] or rows[0]["u"] != mid)
        self.assertTrue([r for r in rows if r["u"] == mid][0]["boosted"])
        # second boost needs wallet money
        from accounts.models import CVBoost
        from django.utils import timezone

        CVBoost.objects.filter(user=mid).update(ends=timezone.now())
        self.assertIsNone(cvboost.active(mid))
        self.client.post(reverse("accounts:cv_boost"))
        self.assertIsNone(cvboost.active(mid))                       # no money, no boost
        w = wallet_for(mid); w.balance = 10; w.save()
        self.client.post(reverse("accounts:cv_boost"))
        self.assertTrue(cvboost.active(mid))
        w.refresh_from_db()
        self.assertEqual(float(w.balance), 8.0)

    def test_boost_needs_published_cv(self):
        from accounts import cvboost

        self.save_cv(self.dev, publish=False)
        with self.assertRaises(cvboost.BoostError):
            cvboost.boost(self.dev)

    def test_cv_view_permissions(self):
        self.save_cv(self.dev)
        outsider = U.objects.create_user(email="o@t.com", password="x12345678", first_name="Out", last_name="Sider")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse("accounts:cv_view", args=[self.dev.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("accounts:cv_view_pdf", args=[self.dev.pk])).status_code, 404)
        self.client.force_login(self.hr)
        self.assertEqual(self.client.get(reverse("accounts:cv_view", args=[self.dev.pk])).status_code, 200)
        r = self.client.get(reverse("accounts:cv_view_pdf", args=[self.dev.pk]))
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.dev.cv.refresh_from_db()
        self.assertEqual(self.dev.cv.views, 1)
        self.client.force_login(self.dev)                            # unpublish hides it again
        self.client.post(reverse("accounts:cv_publish"))
        self.client.force_login(self.hr)
        self.assertEqual(self.client.get(reverse("accounts:cv_view", args=[self.dev.pk])).status_code, 404)

    def test_candidates_only_for_job_owner_and_new_job_redirects(self):
        self.client.force_login(self.dev)
        self.assertEqual(self.client.get(reverse("careers:candidates", args=[self.job.pk])).status_code, 404)
        self.client.force_login(self.hr)
        r = self.client.post(reverse("careers:job_new"), {"title": "Django Dev", "kind": "full_time", "workplace": "onsite", "description": "d", "skills": "Django", "currency": "PKR"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("/candidates/", r["Location"])

    def test_blocked_candidate_hidden(self):
        from moderation.models import UserBlock

        self.save_cv(self.dev)
        UserBlock.objects.create(blocker=self.hr, blocked=self.dev)
        self.client.force_login(self.hr)
        self.assertNotContains(self.client.get(reverse("careers:candidates", args=[self.job.pk])), "Dev One")
