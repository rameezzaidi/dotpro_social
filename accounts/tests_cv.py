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
