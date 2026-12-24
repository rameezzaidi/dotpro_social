from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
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

    def test_room_hidden_until_live_and_own_room_ui_shown(self):
        self.create(kind="audio", scheduled_at=when(1))
        s = LiveSession.objects.get()
        self.client.force_login(self.fan)
        r = self.client.get(s.get_absolute_url())
        self.assertNotContains(r, 'id="live-room"')
        self.client.force_login(self.host)
        self.client.post(reverse("live:start", args=[s.pk]))
        self.client.force_login(self.fan)
        r = self.client.get(s.get_absolute_url())
        self.assertContains(r, 'id="live-room"')
        self.assertContains(r, "live_room.js")
        self.assertNotContains(r, "jit.si")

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


import json  # noqa: E402

from .models import LiveMessage, LiveParticipant, LiveSignal  # noqa: E402


class RtcTests(TestCase):
    def setUp(self):
        self.host, self.a, self.b, self.out = mk("h2@test.com", "Host"), mk("a2@test.com", "Ann"), mk("b2@test.com", "Bob"), mk("x2@test.com", "Out")
        self.s = LiveSession.objects.create(host=self.host, title="Room", scheduled_at=timezone.now(), status="live", started_at=timezone.now())

    def post(self, user, name, data=None):
        self.client.force_login(user)
        return self.client.post(reverse("live:" + name, args=[self.s.pk]), json.dumps(data or {}), content_type="application/json")

    def poll(self, user, since=0, chat=0):
        self.client.force_login(user)
        return self.client.get(reverse("live:rtc_poll", args=[self.s.pk]) + "?since=%d&chat=%d" % (since, chat)).json()

    def test_join_roles_and_roster(self):
        r = self.post(self.host, "rtc_join").json()
        self.assertEqual(r["me"]["role"], "host")
        r = self.post(self.a, "rtc_join").json()
        self.assertEqual(r["me"]["role"], "viewer")
        self.assertTrue(r["ice"] and r["ice"][0]["urls"])
        people = self.poll(self.a)["people"]
        self.assertEqual({p["role"] for p in people}, {"host", "viewer"})

    def test_cannot_poll_or_signal_without_joining_and_ended_room_refuses(self):
        self.assertEqual(self.poll(self.a)["ok"], False)
        self.assertEqual(self.post(self.a, "rtc_signal", {"to": self.host.id, "kind": "sdp", "payload": {}}).status_code, 403)
        services.end(self.s)
        self.assertEqual(self.post(self.a, "rtc_join").status_code, 409)

    def test_signal_delivery_is_private_and_deleted_after_ack(self):
        for u in (self.host, self.a, self.b):
            self.post(u, "rtc_join")
        self.post(self.host, "rtc_signal", {"to": self.a.id, "kind": "sdp", "payload": {"type": "offer", "sdp": "v=0"}})
        self.assertEqual(self.poll(self.b)["signals"], [])
        got = self.poll(self.a)["signals"]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["from"], self.host.id)
        self.assertEqual(json.loads(got[0]["payload"])["type"], "offer")
        self.poll(self.a, since=got[0]["id"])
        self.assertEqual(LiveSignal.objects.count(), 0)

    def test_signal_validation(self):
        self.post(self.host, "rtc_join"); self.post(self.a, "rtc_join")
        for bad in ({"to": self.a.id, "kind": "evil", "payload": {}}, {"to": self.host.id, "kind": "sdp", "payload": {}}, {"to": "x", "kind": "sdp", "payload": {}}):
            self.assertEqual(self.post(self.host, "rtc_signal", bad).status_code, 400)
        big = {"to": self.a.id, "kind": "sdp", "payload": "x" * 30000}
        self.assertEqual(self.post(self.host, "rtc_signal", big).status_code, 413)
        r = self.post(self.host, "rtc_signal", {"to": self.out.id, "kind": "ice", "payload": {}}).json()
        self.assertTrue(r.get("gone"))
        self.assertEqual(LiveSignal.objects.count(), 0)

    @override_settings(LIVE_MAX_PARTICIPANTS=2)
    def test_room_capacity_host_always_fits(self):
        self.post(self.a, "rtc_join"); self.post(self.b, "rtc_join")
        self.assertEqual(self.post(self.out, "rtc_join").status_code, 409)
        self.assertEqual(self.post(self.host, "rtc_join").status_code, 200)

    def test_chat_hand_speaker_and_kick(self):
        self.post(self.host, "rtc_join"); self.post(self.a, "rtc_join")
        self.post(self.a, "rtc_chat", {"body": "  hello   <b>there</b> "})
        m = self.poll(self.host)["chat"]
        self.assertEqual(m[0]["body"], "hello <b>there</b>")   # stored as text; the page uses textContent
        self.assertTrue(self.post(self.a, "rtc_hand").json()["hand"])
        self.assertEqual(self.post(self.a, "rtc_role", {"user": self.host.id, "action": "kick"}).status_code, 404)  # only the host
        self.assertEqual(self.post(self.host, "rtc_role", {"user": self.a.id, "action": "speaker"}).status_code, 200)
        self.assertEqual(self.poll(self.a)["me"]["role"], "speaker")
        self.post(self.host, "rtc_role", {"user": self.a.id, "action": "kick"})
        self.assertEqual(self.poll(self.a)["ok"], False)
        self.assertEqual(self.post(self.a, "rtc_join").status_code, 403)

    @override_settings(LIVE_MAX_SPEAKERS=1)
    def test_speaker_limit(self):
        self.post(self.host, "rtc_join"); self.post(self.a, "rtc_join")
        self.assertEqual(self.post(self.host, "rtc_role", {"user": self.a.id, "action": "speaker"}).status_code, 409)

    def test_private_room_not_joinable_and_end_cleans_up(self):
        self.s.audience = "connections"; self.s.save()
        self.assertEqual(self.post(self.out, "rtc_join").status_code, 404)
        self.post(self.host, "rtc_join"); self.post(self.host, "rtc_signal", {"to": self.host.id, "kind": "ice", "payload": {}})
        services.end(self.s)
        self.assertEqual(LiveParticipant.objects.filter(present=True).count(), 0)

    def test_turn_credentials_are_short_lived_and_signed(self):
        with self.settings(LIVE_TURN_URLS=["turn:t.example.com:3478"], LIVE_TURN_SECRET="s3cret"):
            ice = services.ice_servers(self.a)
        turn = [i for i in ice if "username" in i][0]
        self.assertTrue(turn["username"].endswith(":%d" % self.a.id))
        self.assertTrue(turn["credential"])
