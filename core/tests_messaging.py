from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from chat.models import Conversation, Message
from chat.services import send_message
from moderation.models import UserBlock
from network.models import Connection

AJAX = {"X-Requested-With": "XMLHttpRequest"}


def mk(email, first):
    return User.objects.create_user(email=email, password="Pass@12345", first_name=first, last_name="T")


class MessagingTests(TestCase):
    def setUp(self):
        self.a, self.b, self.c = mk("a@t.t", "Ali"), mk("b@t.t", "Bina"), mk("c@t.t", "Cara")
        Connection.objects.create(sender=self.a, receiver=self.b, status=Connection.ACCEPTED)

    def post(self, who, to, body="hello"):
        self.client.force_login(who)
        return self.client.post(reverse("chat:send", args=[to.id]), {"body": body}, headers=AJAX)

    def test_connection_goes_to_inbox(self):
        self.assertEqual(self.post(self.a, self.b).status_code, 200)
        conv = Conversation.find(self.a, self.b)
        self.assertTrue(conv.accepted)
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("chat:inbox")), "Ali T")

    def test_stranger_message_is_a_request_with_limit(self):
        r = self.post(self.a, self.c)
        self.assertTrue(r.json()["request_sent"])
        conv = Conversation.find(self.a, self.c)
        self.assertFalse(conv.accepted)
        self.assertEqual(self.post(self.a, self.c, "again").status_code, 403)  # waits for accept
        self.client.force_login(self.c)
        inbox = self.client.get(reverse("chat:inbox"))
        self.assertNotContains(inbox, "Ali T")  # not in the inbox tab
        self.assertContains(self.client.get(reverse("chat:inbox") + "?box=requests"), "Ali T")

    def test_request_is_not_marked_seen_until_accepted(self):
        self.post(self.a, self.c)
        self.client.force_login(self.c)
        r = self.client.get(reverse("chat:thread", args=[self.a.id]))
        self.assertContains(r, "Accept")
        self.assertFalse(Message.objects.get().read)
        self.assertEqual(self.client.post(reverse("chat:send", args=[self.a.id]), {"body": "x"}, headers=AJAX).status_code, 403)

    def test_accept_allows_reply_and_moves_to_inbox(self):
        self.post(self.a, self.c)
        self.client.force_login(self.c)
        self.client.post(reverse("chat:accept", args=[self.a.id]))
        self.assertTrue(Conversation.find(self.a, self.c).accepted)
        self.assertEqual(self.client.post(reverse("chat:send", args=[self.a.id]), {"body": "welcome"}, headers=AJAX).status_code, 200)
        self.assertContains(self.client.get(reverse("chat:inbox")), "Ali T")
        # and the original sender can write freely now
        self.assertEqual(self.post(self.a, self.c, "thanks").status_code, 200)

    def test_block_from_request(self):
        self.post(self.a, self.c)
        self.client.force_login(self.c)
        self.client.post(reverse("moderation:block", args=[self.a.id]), {"next": reverse("chat:inbox")})
        self.assertTrue(UserBlock.objects.filter(blocker=self.c, blocked=self.a).exists())
        self.assertEqual(self.post(self.a, self.c, "spam").status_code, 403)

    def test_ignore_hides_request_quietly(self):
        self.post(self.a, self.c)
        self.client.force_login(self.c)
        self.client.post(reverse("chat:ignore", args=[self.a.id]))
        self.assertNotContains(self.client.get(reverse("chat:inbox") + "?box=requests"), "Ali T")

    def test_privacy_connections_only_and_nobody(self):
        self.c.message_privacy = "connections"
        self.c.save()
        self.assertEqual(self.post(self.a, self.c).status_code, 403)
        self.b.message_privacy = "nobody"
        self.b.save()
        self.assertEqual(self.post(self.c, self.b).status_code, 403)

    def test_archive_and_return_on_new_message(self):
        send_message(self.a, self.b, "one")
        self.client.force_login(self.b)
        self.client.post(reverse("chat:archive", args=[self.a.id]), {"action": "archive"})
        self.assertNotContains(self.client.get(reverse("chat:inbox")), "Ali T")
        self.assertContains(self.client.get(reverse("chat:inbox") + "?box=archived"), "Ali T")
        self.assertFalse(Conversation.find(self.a, self.b).is_archived_by(self.a))  # per user
        send_message(self.a, self.b, "two")
        self.assertContains(self.client.get(reverse("chat:inbox")), "Ali T")

    def test_auto_reply_once_and_never_to_requests(self):
        self.b.auto_reply_enabled, self.b.auto_reply_text = True, "Away until Monday"
        self.b.save()
        send_message(self.a, self.b, "hi")
        send_message(self.a, self.b, "hello?")
        autos = Message.objects.filter(is_auto=True)
        self.assertEqual(autos.count(), 1)
        self.assertEqual(autos.get().sender, self.b)
        # stranger -> request: no auto reply
        self.c.auto_reply_enabled, self.c.auto_reply_text = True, "busy"
        self.c.save()
        send_message(self.b, self.c, "yo")
        self.assertFalse(Message.objects.filter(sender=self.c, is_auto=True).exists())

    def test_read_receipts_off_hides_seen(self):
        send_message(self.a, self.b, "hi")
        self.b.show_read_receipts = False
        self.b.save()
        self.client.force_login(self.b)
        self.client.get(reverse("chat:thread", args=[self.a.id]))
        self.client.force_login(self.a)
        r = self.client.get(reverse("chat:poll", args=[self.b.id]) + "?after=0")
        self.assertEqual(r.json()["seen_upto"], 0)


class PrivacyTests(TestCase):
    def setUp(self):
        self.a, self.b, self.c = mk("a@t.t", "Ali"), mk("b@t.t", "Bina"), mk("c@t.t", "Cara")
        Connection.objects.create(sender=self.a, receiver=self.b, status=Connection.ACCEPTED)

    def test_hidden_from_search_but_visible_to_connections(self):
        self.b.searchable = False
        self.b.save()
        self.client.force_login(self.c)
        self.assertNotContains(self.client.get(reverse("accounts:search") + "?q=Bina"), "Bina T")
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse("accounts:search") + "?q=Bina"), "Bina T")

    def test_private_profile_shows_limited_card(self):
        self.b.profile_visibility, self.b.headline = "connections", "Secret job"
        self.b.save()
        self.client.force_login(self.c)
        r = self.client.get(self.b.get_absolute_url())
        self.assertContains(r, "This profile is private")
        self.assertEqual(self.b.profile_views.count() if hasattr(self.b, "profile_views") else 0, 0)
        self.client.force_login(self.a)
        self.assertNotContains(self.client.get(self.b.get_absolute_url()), "This profile is private")

    def test_privacy_page_saves_and_validates_auto_reply(self):
        self.client.force_login(self.a)
        url = reverse("accounts:privacy")
        self.assertEqual(self.client.get(url).status_code, 200)
        bad = {"message_privacy": "everyone", "profile_visibility": "everyone", "auto_reply_enabled": "on", "auto_reply_text": "", "whatsapp_visibility": "connections"}
        self.assertContains(self.client.post(url, bad), "Write the message")
        ok = {"message_privacy": "connections", "profile_visibility": "connections", "show_read_receipts": "on", "auto_reply_enabled": "on", "auto_reply_text": "Back soon", "whatsapp_visibility": "connections"}
        self.client.post(url, ok)
        self.a.refresh_from_db()
        self.assertEqual((self.a.message_privacy, self.a.profile_visibility, self.a.searchable, self.a.auto_reply_text), ("connections", "connections", False, "Back soon"))

    def test_no_native_dialogs_left(self):
        import pathlib, re
        root = pathlib.Path(__file__).resolve().parent.parent
        js = "\n".join(l.split("//")[0] if "http" not in l else l for l in (root / "static/js/app.js").read_text().splitlines())
        self.assertFalse(re.search(r"window\.confirm\(|[^.\w]confirm\(|[^.\w]alert\(", js.replace("window.alert = function", "")), "native dialog found")
