from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from community.models import Group, GroupMember
from network.models import Connection
from notifications.models import Notification

from . import services
from .models import LiveRSVP, LiveSession

U = get_user_model()


def mk(email, first="A"):
    return U.objects.create_user(email=email, password="x12345678", first_name=first, last_name="T")


def connect(a, b):
    Connection.objects.create(sender=a, receiver=b, status="accepted")


def when(hours=2):
    return (timezone.localtime() + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")


class LiveTests(TestCase):
    def setUp(self):
        self.host, self.fan, self.other = mk("h@test.com", "Host"), mk("f@test.com", "Fan"), mk("o@test.com", "Other")
        connect(self.host, self.fan)

    def create(self, **kw):
        self.client.force_login(self.host)
        data = {"title": "Python Q&A", "description": "", "kind": "video", "audience": "public", "group": "", "scheduled_at": ""}
        data.update(kw)
        return self.client.post(reverse("live:new"), data)

    def test_go_live_now(self):
        r = self.create()
        s = LiveSession.objects.get()
        self.assertRedirects(r, s.get_absolute_url())
        self.assertEqual(s.status, "live")
        self.assertTrue(s.room.startswith("pronet-"))
        self.assertTrue(Notification.objects.filter(recipient=self.fan, kind="live_started").exists())

    def test_schedule_and_notify_then_start(self):
        self.create(scheduled_at=when(3))
        s = LiveSession.objects.get()
        self.assertEqual(s.status, "scheduled")
        self.assertTrue(Notification.objects.filter(recipient=self.fan, kind="live_scheduled").exists())
        self.client.force_login(self.fan)
        self.client.post(reverse("live:rsvp", args=[s.pk]))
        self.assertEqual(LiveRSVP.objects.count(), 1)
        self.client.post(reverse("live:start", args=[s.pk]))  # a fan cannot start it
        s.refresh_from_db(); self.assertEqual(s.status, "scheduled")
        self.client.force_login(self.host)
        self.client.post(reverse("live:start", args=[s.pk]))
        s.refresh_from_db(); self.assertEqual(s.status, "live")
        self.assertEqual(Notification.objects.filter(recipient=self.fan, kind="live_started").count(), 1)

    def test_past_time_rejected(self):
        r = self.create(scheduled_at=when(-5))
        self.assertEqual(LiveSession.objects.count(), 0)
        self.assertContains(r, "Choose a time in the future.")

    def test_connections_only_visibility(self):
        self.create(audience="connections")
        s = LiveSession.objects.get()
        self.client.force_login(self.fan)
        self.assertEqual(self.client.get(s.get_absolute_url()).status_code, 200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(s.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse("live:home")), "Python Q&amp;A")

    def test_group_session_members_only_and_admin_only(self):
        g = Group.objects.create(name="Pythonistas", creator=self.host)
        GroupMember.objects.create(group=g, user=self.host, role="admin", status="active")
        GroupMember.objects.create(group=g, user=self.fan, role="member", status="active")
        # a normal member cannot pick the group
        self.client.force_login(self.fan)
        r = self.client.post(reverse("live:new"), {"title": "X", "kind": "video", "audience": "public", "group": g.pk, "scheduled_at": ""})
        self.assertEqual(LiveSession.objects.count(), 0)
        self.create(group=g.pk, scheduled_at=when(4))
        s = LiveSession.objects.get()
        self.assertEqual(s.group, g)
        self.assertTrue(Notification.objects.filter(recipient=self.fan, kind="live_scheduled").exists())
        self.client.force_login(self.fan); self.assertEqual(self.client.get(s.get_absolute_url()).status_code, 200)
        self.client.force_login(self.other); self.assertEqual(self.client.get(s.get_absolute_url()).status_code, 404)
        self.client.force_login(self.host)
        self.assertContains(self.client.get(g.get_absolute_url()), "Python")

    def test_audio_room_url_and_hidden_until_live(self):
        self.create(kind="audio", scheduled_at=when(1))
        s = LiveSession.objects.get()
        self.client.force_login(self.fan)
        self.assertNotContains(self.client.get(s.get_absolute_url()), s.room)  # room name is not shown before it starts
        url = services.room_url(s, self.fan, embed=True)
        self.assertIn(s.room, url)
        self.assertIn("startAudioOnly=true", url)
        self.client.force_login(self.host)
        self.client.post(reverse("live:start", args=[s.pk]))
        self.client.force_login(self.fan)
        self.assertContains(self.client.get(s.get_absolute_url()), s.room)

    def test_end_cancel_and_stale(self):
        self.create()
        s = LiveSession.objects.get()
        self.client.post(reverse("live:end", args=[s.pk]))
        s.refresh_from_db(); self.assertEqual(s.status, "ended")
        old = LiveSession.objects.create(host=self.host, title="Old", scheduled_at=timezone.now() - timedelta(days=3))
        services.expire_stale(); old.refresh_from_db(); self.assertEqual(old.status, "ended")
        self.create(scheduled_at=when(5))
        c = LiveSession.objects.filter(status="scheduled").get()
        LiveRSVP.objects.create(session=c, user=self.fan)
        self.client.post(reverse("live:cancel", args=[c.pk]))
        c.refresh_from_db(); self.assertEqual(c.status, "cancelled")
        self.assertTrue(Notification.objects.filter(recipient=self.fan, kind="live_cancelled").exists())

    def test_home_pages_render(self):
        self.create()
        self.client.force_login(self.fan)
        self.assertContains(self.client.get(reverse("live:home")), "Python Q&amp;A")
        self.assertContains(self.client.get(reverse("feed:home")), "Python Q")
