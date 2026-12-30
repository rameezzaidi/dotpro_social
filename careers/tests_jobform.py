from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Application, Job, JobQuestion

U = get_user_model()


class JobApplicationFormTests(TestCase):
    def setUp(self):
        self.boss = U.objects.create_user(email="b@t.com", password="x12345678", first_name="Boss", last_name="B")
        self.cand = U.objects.create_user(email="c@t.com", password="x12345678", first_name="Cand", last_name="C")
        self.job = Job.objects.create(poster=self.boss, title="Django dev", description="Build things", ask_phone=True, ask_experience=True, ask_notice=True)
        self.q1 = JobQuestion.objects.create(job=self.job, text="Do you know Django?", kind="yesno", required=True, must_be="yes", order=0)
        self.q2 = JobQuestion.objects.create(job=self.job, text="Preferred shift", kind="choice", choices="Day, Night", required=True, order=1)
        self.q3 = JobQuestion.objects.create(job=self.job, text="Why us?", kind="text", required=False, order=2)

    def data(self, **kw):
        d = {"phone": "+923001234567", "experience_years": "3", "notice": "2 weeks", f"q_{self.q1.pk}": "yes", f"q_{self.q2.pk}": "Day", "cover_letter": "Hi"}
        d.update(kw)
        return d

    def test_form_shows_job_specific_fields_under_description(self):
        self.client.force_login(self.cand)
        html = self.client.get(self.job.get_absolute_url()).content.decode()
        self.assertIn('id="apply"', html)
        for t in ("Do you know Django?", "Preferred shift", "Years of experience", "Phone number", "Notice period"):
            self.assertIn(t, html)
        self.assertLess(html.index("Build things"), html.index("Do you know Django?"))

    def test_job_without_extras_shows_plain_form(self):
        j = Job.objects.create(poster=self.boss, title="Plain", description="x")
        self.client.force_login(self.cand)
        html = self.client.get(j.get_absolute_url()).content.decode()
        self.assertNotIn("Phone number", html)
        self.assertIn("Submit application", html)

    def test_required_answers_enforced(self):
        self.client.force_login(self.cand)
        r = self.client.post(self.job.get_absolute_url(), self.data(**{f"q_{self.q2.pk}": ""}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Application.objects.count(), 0)
        r = self.client.post(self.job.get_absolute_url(), self.data(phone=""))
        self.assertEqual(Application.objects.count(), 0)

    def test_submit_saves_answers_and_flags_knockout(self):
        self.client.force_login(self.cand)
        r = self.client.post(self.job.get_absolute_url(), self.data(**{f"q_{self.q1.pk}": "no"}))
        self.assertEqual(r.status_code, 302)
        a = Application.objects.get()
        self.assertEqual((a.phone, a.experience_years, a.notice), ("+923001234567", 3, "2 weeks"))
        ans = {x.question_text: (x.answer, x.meets) for x in a.answers.all()}
        self.assertEqual(ans["Do you know Django?"], ("No", False))
        self.assertEqual(ans["Preferred shift"], ("Day", True))
        self.client.force_login(self.boss)
        html = self.client.get(reverse("careers:applicants", args=[self.job.pk])).content.decode()
        self.assertIn("Do you know Django?", html)
        self.assertIn("Does not meet requirement", html)
        self.assertIn("+923001234567", html)

    def test_invalid_choice_rejected(self):
        self.client.force_login(self.cand)
        self.client.post(self.job.get_absolute_url(), self.data(**{f"q_{self.q2.pk}": "Evening"}))
        self.assertEqual(Application.objects.count(), 0)

    def test_recruiter_builds_questions_in_job_form(self):
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("careers:job_new")), "Application form for this job")
        d = {"title": "QA", "kind": "full_time", "workplace": "remote", "description": "Test things", "currency": "PKR", "is_open": "on", "ask_phone": "on",
             "q-TOTAL_FORMS": "3", "q-INITIAL_FORMS": "0", "q-MIN_NUM_FORMS": "0", "q-MAX_NUM_FORMS": "8",
             "q-0-text": "Can you work nights?", "q-0-kind": "yesno", "q-0-required": "on", "q-0-must_be": "yes",
             "q-1-text": "", "q-1-kind": "text", "q-2-text": "Pick one", "q-2-kind": "choice", "q-2-choices": "A, B", "q-2-required": "on"}
        r = self.client.post(reverse("careers:job_new"), d)
        self.assertEqual(r.status_code, 302)
        job = Job.objects.get(title="QA")
        self.assertEqual([q.text for q in job.questions.all()], ["Can you work nights?", "Pick one"])
        self.assertTrue(job.ask_phone)
        d["q-2-choices"] = ""
        d["title"] = "QA2"
        self.assertEqual(self.client.post(reverse("careers:job_new"), d).status_code, 200)    # choice question without options

    def test_only_owner_edits_questions(self):
        self.client.force_login(self.cand)
        self.assertEqual(self.client.get(reverse("careers:job_edit", args=[self.job.pk])).status_code, 404)
