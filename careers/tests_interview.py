from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from careers.models import Application, Interview, Job
from chat.models import Message


def mk(email, name):
    return User.objects.create_user(email=email, password="Test12345!x", first_name=name, last_name="T")


class InterviewTests(TestCase):
    def setUp(self):
        self.rec, self.cand = mk("r@x.test", "Rec"), mk("c@x.test", "Cand")
        self.job = Job.objects.create(poster=self.rec, title="Dev", description="x")
        self.app = Application.objects.create(job=self.job, applicant=self.cand)

    def when(self, days=2):
        return (timezone.localtime() + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")

    def test_schedule_and_reply(self):
        self.client.force_login(self.rec)
        url = reverse("careers:interview_new", args=[self.app.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {"scheduled_at": self.when(), "duration": 30, "mode": "video", "where": "https://meet.test/abc", "note": "hi"})
        self.assertEqual(r.status_code, 302)
        iv = Interview.objects.get()
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, "interviewing")
        self.assertTrue(self.cand.notifications.filter(kind="interview_new").exists())
        self.client.force_login(self.cand)
        self.assertContains(self.client.get(reverse("careers:my_applications")), "meet.test")
        self.client.post(reverse("careers:interview_respond", args=[iv.pk]), {"action": "accept"})
        iv.refresh_from_db()
        self.assertEqual(iv.status, "accepted")
        self.assertTrue(self.rec.notifications.filter(kind="interview_reply").exists())
        self.assertIn("calendar.google.com", iv.calendar_url())

    def test_validation_and_permissions(self):
        self.client.force_login(self.rec)
        url = reverse("careers:interview_new", args=[self.app.pk])
        self.client.post(url, {"scheduled_at": self.when(-1), "duration": 30, "mode": "video", "where": "x"})
        self.client.post(url, {"scheduled_at": self.when(), "duration": 30, "mode": "video", "where": ""})
        self.assertEqual(Interview.objects.count(), 0)
        other = mk("o@x.test", "Oth")
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        iv = Interview.objects.create(application=self.app, scheduled_at=timezone.now() + timedelta(days=1), mode="phone")
        self.assertEqual(self.client.post(reverse("careers:interview_respond", args=[iv.pk]), {"action": "accept"}).status_code, 404)


class LocationTests(TestCase):
    def setUp(self):
        self.a, self.b = mk("a@x.test", "A"), mk("b@x.test", "B")
        from network.models import Connection
        if True:
            Connection.objects.create(sender=self.a, receiver=self.b, status="accepted")

    def test_send_location(self):
        self.client.force_login(self.a)
        url = reverse("chat:send_location", args=[self.b.id])
        bad = self.client.post(url, {"lat": "999", "lng": "1"})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.post(url, {"lat": "abc", "lng": "1"}).status_code, 400)
        r = self.client.post(url, {"lat": "24.86146", "lng": "67.00994", "label": "Karachi"})
        self.assertEqual(r.status_code, 200)
        m = Message.objects.get()
        self.assertEqual(float(m.lat), 24.86146)
        self.assertIn("openstreetmap.org", r.json()["html"])
        self.assertIn("marker=24.86146", m.map_embed)
