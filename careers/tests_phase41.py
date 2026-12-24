import datetime
import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import CVProfile, Experience, Skill
from notifications.models import Notification

from .models import Application, Job, Shortlist

U = get_user_model()


class Phase41Tests(TestCase):
    def setUp(self):
        self.hr = U.objects.create_user(email="hr@t.com", password="x12345678", first_name="Hira", last_name="HR")
        self.dev = U.objects.create_user(email="dev@t.com", password="x12345678", first_name="Dev", last_name="One", headline="Python dev")
        Skill.objects.create(user=self.dev, name="Python")
        Experience.objects.create(user=self.dev, title="Dev", company="Acme", start_date=datetime.date(2020, 1, 1), is_current=True)
        self.job = Job.objects.create(poster=self.hr, title="Python Developer", description="x", skills="Python, SQL")

    def publish(self):
        CVProfile.objects.create(user=self.dev, published=True)

    def test_apply_with_cv_lets_recruiter_open_even_if_unpublished(self):
        self.publish()
        self.client.force_login(self.dev)
        r = self.client.post(reverse("careers:job", args=[self.job.pk]), {"cover_letter": "hi", "with_cv": "on"})
        self.assertEqual(r.status_code, 302)
        a = Application.objects.get()
        self.assertTrue(a.with_cv)
        CVProfile.objects.filter(user=self.dev).update(published=False)
        self.client.force_login(self.hr)
        self.assertEqual(self.client.get(reverse("accounts:cv_view", args=[self.dev.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("careers:applicants", args=[self.job.pk])), "View CV")

    def test_apply_without_cv_has_no_checkbox_and_no_access(self):
        self.client.force_login(self.dev)
        r = self.client.get(reverse("careers:job", args=[self.job.pk]))
        self.assertNotContains(r, 'name="with_cv"')
        self.client.post(reverse("careers:job", args=[self.job.pk]), {"cover_letter": "hi"})
        self.assertFalse(Application.objects.get().with_cv)

    def test_cover_letter_draft(self):
        self.client.force_login(self.dev)
        r = self.client.get(reverse("careers:job", args=[self.job.pk]) + "?draft=1")
        self.assertContains(r, "Python Developer position")
        self.assertContains(r, "Dev One")

    def test_shortlist_toggle_note_and_notification(self):
        self.client.force_login(self.hr)
        self.client.post(reverse("careers:shortlist_toggle", args=[self.dev.pk]), {"job": self.job.pk})
        row = Shortlist.objects.get()
        self.assertTrue(Notification.objects.filter(recipient=self.dev, kind="cv_shortlisted").exists())
        self.client.post(reverse("careers:shortlist"), {"id": row.pk, "note": "call monday"})
        self.assertContains(self.client.get(reverse("careers:shortlist")), "call monday")
        self.client.post(reverse("careers:shortlist_toggle", args=[self.dev.pk]))
        self.assertEqual(Shortlist.objects.count(), 0)

    def test_shortlist_needs_a_posted_job_and_is_private(self):
        self.client.force_login(self.dev)
        self.assertEqual(self.client.post(reverse("careers:shortlist_toggle", args=[self.hr.pk])).status_code, 404)
        Shortlist.objects.create(recruiter=self.hr, candidate=self.dev, note="secret")
        self.assertNotContains(self.client.get(reverse("careers:shortlist")), "secret")

    def test_cv_view_notifies_once_a_day(self):
        self.publish()
        self.client.force_login(self.hr)
        for _ in range(3):
            self.client.get(reverse("accounts:cv_view", args=[self.dev.pk]))
        self.assertEqual(Notification.objects.filter(recipient=self.dev, kind="cv_viewed").count(), 1)

    def test_cv_import_suggests_and_adds_skills(self):
        import zipfile

        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("word/document.xml", "<w:document><w:p><w:t>Experienced in Python, Django and PostgreSQL. Also Excel.</w:t></w:p></w:document>")
        self.client.force_login(self.dev)
        r = self.client.post(reverse("accounts:cv_import"), {"file": SimpleUploadedFile("cv.docx", b.getvalue())})
        self.assertContains(r, "Django")
        self.assertContains(r, "PostgreSQL")
        self.assertNotContains(r, 'value="Python"')       # already on the profile
        self.client.post(reverse("accounts:cv_import"), {"add": 1, "skill": ["Django", "Excel"]})
        self.assertTrue(Skill.objects.filter(user=self.dev, name="Django").exists())
        bad = self.client.post(reverse("accounts:cv_import"), {"file": SimpleUploadedFile("x.exe", b"MZ")})
        self.assertContains(bad, "Upload a PDF")
