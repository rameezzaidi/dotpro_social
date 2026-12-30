from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from notifications.models import Notification

from .models import Lead, LeadForm

U = get_user_model()


class LeadgenTests(TestCase):
    def setUp(self):
        self.owner = U.objects.create_user(email="o@t.com", password="x12345678", first_name="Owner", last_name="O")
        self.other = U.objects.create_user(email="x@t.com", password="x12345678", first_name="Other", last_name="X")
        self.form = LeadForm.objects.create(owner=self.owner, title="Free quote", question="Budget?", show_on_profile=True)
        self.url = reverse("leadgen:public", args=[self.form.slug])

    def post(self, **kw):
        data = {"name": "Sara", "email": "sara@x.com", "phone": "+923001234567", "message": "Need a site", "answer": "5k"}
        data.update(kw)
        return self.client.post(self.url, data)

    def test_anonymous_submit_creates_lead_and_notifies(self):
        self.assertContains(self.client.get(self.url), "Free quote")
        r = self.post()
        self.assertRedirects(r, reverse("leadgen:thanks", args=[self.form.slug]))
        lead = Lead.objects.get()
        self.assertEqual((lead.name, lead.status, lead.answer), ("Sara", "new", "5k"))
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind="lead_new").exists())
        self.form.refresh_from_db()
        self.assertEqual(self.form.views, 1)

    def test_honeypot_duplicate_and_rate_limit(self):
        self.post(site_url="http://spam")
        self.assertEqual(Lead.objects.count(), 0)
        self.post()
        self.post()                                         # same email in 24h
        self.assertEqual(Lead.objects.count(), 1)
        for i in range(8):
            self.post(email=f"p{i}@x.com")
        self.assertEqual(Lead.objects.count(), 5)           # 5 per form per hour

    def test_validation_and_closed(self):
        self.assertEqual(self.post(email="bad").status_code, 200)
        self.assertEqual(self.post(phone="12").status_code, 200)
        self.assertEqual(Lead.objects.count(), 0)
        LeadForm.objects.filter(pk=self.form.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.url).status_code, 410)

    def test_owner_inbox_update_filter_export(self):
        self.post(name="=cmd|' /C calc'!A0", email="a@x.com")
        lead = Lead.objects.get()
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("leadgen:dashboard")), "Free quote")
        self.client.post(reverse("leadgen:lead_update", args=[lead.pk]), {"status": "won", "note": "paid"})
        lead.refresh_from_db()
        self.assertEqual((lead.status, lead.note), ("won", "paid"))
        self.assertContains(self.client.get(reverse("leadgen:inbox", args=[self.form.pk]) + "?status=won"), "paid")
        self.assertNotContains(self.client.get(reverse("leadgen:inbox", args=[self.form.pk]) + "?status=lost"), "paid")
        csv_ = self.client.get(reverse("leadgen:export", args=[self.form.pk])).content.decode()
        self.assertIn("'=cmd", csv_)                         # formula injection neutralised
        self.client.post(reverse("leadgen:lead_delete", args=[lead.pk]))
        self.assertEqual(Lead.objects.count(), 0)

    def test_other_users_cannot_touch_it(self):
        self.post()
        lead = Lead.objects.get()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("leadgen:inbox", args=[self.form.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("leadgen:lead_update", args=[lead.pk]), {"status": "lost"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("leadgen:export", args=[self.form.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("leadgen:form_delete", args=[self.form.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("leadgen:dashboard")).status_code, 302)

    def test_create_edit_limit_and_profile_button(self):
        self.client.force_login(self.owner)
        r = self.client.post(reverse("leadgen:form_new"), {"title": "Hire me", "thank_you": "ok", "ask_phone": "on", "is_active": "on", "show_on_profile": "on"})
        self.assertEqual(r.status_code, 302)
        new = LeadForm.objects.get(title="Hire me")
        self.form.refresh_from_db()
        self.assertFalse(self.form.show_on_profile)         # only one profile button
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("accounts:profile", args=[self.owner.slug])), new.get_absolute_url())
        self.client.force_login(self.owner)
        for i in range(12):
            self.client.post(reverse("leadgen:form_new"), {"title": f"F{i}", "thank_you": "ok"})
        self.assertEqual(LeadForm.objects.filter(owner=self.owner).count(), 10)

    def test_logged_in_submitter_is_linked_and_blocked_one_gets_404(self):
        self.client.force_login(self.other)
        self.assertContains(self.client.get(self.url), "other@" if False else "x@t.com")
        self.post(email="x@t.com")
        self.assertEqual(Lead.objects.get().user, self.other)
        from moderation.models import UserBlock

        UserBlock.objects.create(blocker=self.owner, blocked=self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
