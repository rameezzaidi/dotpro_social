from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .services import clean_phone, notify

U = get_user_model()


class WhatsAppAndPollTests(TestCase):
    def setUp(self):
        self.a = U.objects.create_user(email="a@t.com", password="x12345678", first_name="A", last_name="T", whatsapp="+92 300 1234567", whatsapp_alerts=True)
        self.b = U.objects.create_user(email="b@t.com", password="x12345678", first_name="B", last_name="T")

    def test_clean_phone(self):
        self.assertEqual(clean_phone("+92 300-1234567"), "923001234567")
        self.assertEqual(clean_phone("123"), "")

    def test_off_by_default(self):
        with mock.patch("requests.post") as post:
            notify(self.a, self.b, "connection_request")
        post.assert_not_called()

    @override_settings(WHATSAPP_ENABLED=True, WHATSAPP_TOKEN="tok", WHATSAPP_PHONE_ID="123", WHATSAPP_TEMPLATE="")
    def test_sends_only_to_opted_in_with_number(self):
        with mock.patch("requests.post") as post:
            notify(self.a, self.b, "connection_request")
            self.assertEqual(post.call_count, 1)
            self.assertEqual(post.call_args.kwargs["json"]["to"], "923001234567")
            notify(self.a, self.b, "like")  # quiet kind, never sent
            self.a.whatsapp_alerts = False
            self.a.save()
            notify(self.a, self.b, "connection_request")
            self.assertEqual(post.call_count, 1)

    @override_settings(WHATSAPP_ENABLED=True, WHATSAPP_TOKEN="tok", WHATSAPP_PHONE_ID="123", WHATSAPP_TEMPLATE="pronet_alert")
    def test_template_mode(self):
        with mock.patch("requests.post") as post:
            notify(self.a, self.b, "connection_request")
        self.assertEqual(post.call_args.kwargs["json"]["type"], "template")

    def test_poll_endpoint(self):
        notify(self.a, self.b, "connection_request")
        self.client.force_login(self.a)
        d = self.client.get(reverse("notifications:poll")).json()
        self.assertEqual(d["notifications"], 1)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("notifications:poll")).status_code, 302)
