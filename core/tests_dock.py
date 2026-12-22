from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from chat.models import Conversation, Message
from chat.services import send_message
from moderation.services import block_user
from network.models import Connection


def mk(email, first):
    return User.objects.create_user(email=email, password="pw12345678", first_name=first, last_name="Test")


class DockTests(TestCase):
    def setUp(self):
        self.a, self.b, self.c = mk("a@t.t", "Ann"), mk("b@t.t", "Bob"), mk("c@t.t", "Cat")
        Connection.objects.create(sender=self.a, receiver=self.b, status="accepted")
        self.client.force_login(self.a)

    def test_dock_on_pages_but_not_for_anonymous(self):
        self.assertContains(self.client.get(reverse("feed:home")), 'id="chat-dock"')
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("accounts:login")), 'id="chat-dock"')

    def test_list_shows_conversations_and_unread(self):
        send_message(self.b, self.a, "hello dock")
        d = self.client.get(reverse("chat:dock_list")).json()
        self.assertEqual(d["unread"], 1)
        self.assertIn("hello dock", d["html"])
        self.assertIn("Bob Test", d["html"])

    def test_thread_marks_read_and_returns_messages(self):
        send_message(self.b, self.a, "ping")
        d = self.client.get(reverse("chat:dock_thread", args=[self.b.id])).json()
        self.assertTrue(d["can_send"])
        self.assertIn("ping", d["html"])
        self.assertEqual(Message.objects.filter(read=False).count(), 0)

    def test_send_and_poll_work_from_the_dock(self):
        d = self.client.get(reverse("chat:dock_thread", args=[self.b.id])).json()
        r = self.client.post(d["send_url"], {"body": "hi bob"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Message.objects.filter(sender=self.a).count(), 1)
        self.assertEqual(self.client.get(d["poll_url"] + "?after=0").json()["count"], 1)

    def test_stranger_is_a_request_and_cannot_be_read_by_third_party(self):
        d = self.client.get(reverse("chat:dock_thread", args=[self.c.id])).json()
        self.assertTrue(d["can_send"] and d["request"])           # first message becomes a message request
        send_message(self.c, self.a, "hey")                        # request pending for A
        d = self.client.get(reverse("chat:dock_thread", args=[self.c.id])).json()
        self.assertTrue(d["pending"] and not d["can_send"])
        self.assertEqual(Message.objects.filter(read=False).count(), 1)  # opening a request does not mark it seen

    def test_blocked_and_self_are_404(self):
        self.assertEqual(self.client.get(reverse("chat:dock_thread", args=[self.a.id])).status_code, 404)
        block_user(self.a, self.b)
        self.assertEqual(self.client.get(reverse("chat:dock_thread", args=[self.b.id])).status_code, 404)

    def test_conversation_content_is_private(self):
        send_message(self.b, self.a, "secret")
        self.client.force_login(self.c)
        self.assertNotIn("secret", self.client.get(reverse("chat:dock_list")).json()["html"])

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("chat:dock_list")).status_code, 302)


class PremiumProfileTests(TestCase):
    def test_profile_has_animated_parts_and_stats(self):
        a = mk("p@t.t", "Pia")
        self.client.force_login(a)
        r = self.client.get(a.get_absolute_url())
        for token in ("av-ring", "pstats", 'class="orb o1"', "profile.js", "reveal"):
            self.assertContains(r, token)
