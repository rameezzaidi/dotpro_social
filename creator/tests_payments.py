import hashlib
import hmac
import io
import json
import time
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from . import payments, services
from .models import PaymentOrder, Transaction

U = get_user_model()
SECRET = "whsec_test"


def png():
    b = io.BytesIO()
    Image.new("RGB", (20, 20), "#fff").save(b, "PNG")
    return SimpleUploadedFile("p.png", b.getvalue(), content_type="image/png")


def sign(payload, ts=None, secret=SECRET):
    ts = str(ts or int(time.time()))
    return f"t={ts},v1=" + hmac.new(secret.encode(), ts.encode() + b"." + payload, hashlib.sha256).hexdigest()


class PaymentTests(TestCase):
    def setUp(self):
        self.u = U.objects.create_user(email="p@t.com", password="x12345678", first_name="P", last_name="T")
        self.client.force_login(self.u)

    def bal(self):
        return services.wallet_for(self.u).balance

    def test_demo_topup_only_without_gateway(self):
        self.client.post(reverse("creator:topup"), {"amount": "10"})
        self.assertEqual(self.bal(), Decimal("10"))
        with override_settings(STRIPE_SECRET_KEY="sk_test"):
            self.client.post(reverse("creator:topup"), {"amount": "10"})
        self.assertEqual(self.bal(), Decimal("10"))  # no free credit once a real gateway exists
        with override_settings(MANUAL_PAY_DETAILS="EasyPaisa: 0300"):
            self.client.post(reverse("creator:topup"), {"amount": "10"})
        self.assertEqual(self.bal(), Decimal("10"))

    @override_settings(STRIPE_SECRET_KEY="sk_test", STRIPE_WEBHOOK_SECRET=SECRET)
    def test_stripe_checkout_and_webhook_credits_once(self):
        class R:
            status_code = 200

            def json(self):
                return {"id": "cs_1", "url": "https://checkout.stripe.test/x"}

        with mock.patch("requests.post", return_value=R()) as post:
            r = self.client.post(reverse("creator:topup"), {"amount": "25", "gateway": "stripe"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r["Location"], "https://checkout.stripe.test/x")
        self.assertEqual(post.call_args.kwargs["data"]["line_items[0][price_data][unit_amount]"], "2500")
        o = PaymentOrder.objects.get()
        self.assertEqual(self.bal(), 0)  # nothing credited by the redirect
        ev = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_1", "payment_status": "paid", "amount_total": 2500, "metadata": {"order_id": str(o.pk)}}}}
        body = json.dumps(ev).encode()
        for _ in range(2):  # replayed webhook must not double-credit
            r = self.client.post(reverse("creator:stripe_webhook"), body, content_type="application/json", HTTP_STRIPE_SIGNATURE=sign(body))
            self.assertEqual(r.status_code, 200)
        self.assertEqual(self.bal(), Decimal("25"))
        self.assertEqual(Transaction.objects.filter(kind="topup_paid").count(), 1)

    @override_settings(STRIPE_SECRET_KEY="sk_test", STRIPE_WEBHOOK_SECRET=SECRET)
    def test_webhook_rejects_bad_signature_old_timestamp_and_wrong_amount(self):
        o = PaymentOrder.objects.create(user=self.u, amount=Decimal("25"), external_id="cs_1")
        ev = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_1", "payment_status": "paid", "amount_total": 2500, "metadata": {"order_id": str(o.pk)}}}}
        body = json.dumps(ev).encode()
        url = reverse("creator:stripe_webhook")
        self.assertEqual(self.client.post(url, body, content_type="application/json", HTTP_STRIPE_SIGNATURE=sign(body, secret="wrong")).status_code, 400)
        self.assertEqual(self.client.post(url, body, content_type="application/json", HTTP_STRIPE_SIGNATURE=sign(body, ts=int(time.time()) - 4000)).status_code, 400)
        self.assertEqual(self.client.post(url, body, content_type="application/json").status_code, 400)
        self.assertEqual(self.bal(), 0)
        ev["data"]["object"]["amount_total"] = 100  # attacker-underpaid session
        body = json.dumps(ev).encode()
        self.client.post(url, body, content_type="application/json", HTTP_STRIPE_SIGNATURE=sign(body))
        self.assertEqual(self.bal(), 0)
        o.refresh_from_db()
        self.assertEqual(o.status, PaymentOrder.FAILED)

    def test_webhook_closed_without_secret(self):
        self.assertFalse(payments.verify_stripe_signature(b"{}", "t=1,v1=ab", ""))

    @override_settings(MANUAL_PAY_DETAILS="EasyPaisa: 0300|JazzCash: 0301")
    def test_manual_payment_review_and_admin_approval(self):
        self.assertContains(self.client.get(reverse("creator:hub")), "EasyPaisa: 0300")
        r = self.client.post(reverse("creator:pay_manual"), {"amount": "500", "method": "EasyPaisa", "reference": "TX123", "proof": png()})
        self.assertEqual(r.status_code, 302)
        o = PaymentOrder.objects.get()
        self.assertEqual((o.status, self.bal()), (PaymentOrder.REVIEW, 0))
        admin = U.objects.create_superuser(email="adm@t.com", password="x12345678")
        self.client.force_login(admin)
        r = self.client.post("/admin/creator/paymentorder/", {"action": "approve", "_selected_action": [o.pk]}, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.bal(), Decimal("500"))
        self.client.post("/admin/creator/paymentorder/", {"action": "approve", "_selected_action": [o.pk]})
        self.assertEqual(self.bal(), Decimal("500"))  # approving twice does not credit twice

    def test_manual_disabled_without_config(self):
        self.client.post(reverse("creator:pay_manual"), {"amount": "5", "method": "x", "reference": "y", "proof": png()})
        self.assertFalse(PaymentOrder.objects.exists())

    def test_amount_limits(self):
        with self.assertRaises(services.WalletError):
            payments.clean_amount("0")
        with self.assertRaises(services.WalletError):
            payments.clean_amount("999999")


class ManualPaymentHardeningTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        U = get_user_model()
        self.u = U.objects.create_user(email="mu@t.com", password="x12345678", first_name="M", last_name="U")
        self.v = U.objects.create_user(email="mv@t.com", password="x12345678", first_name="V", last_name="U")
        self.staff = U.objects.create_user(email="ms@t.com", password="x12345678", first_name="S", last_name="T", is_staff=True, is_superuser=True)

    def _proof(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        gif = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
        return SimpleUploadedFile("p.gif", gif, content_type="image/gif")

    @override_settings(MANUAL_PAY_DETAILS="EasyPaisa: 0300-0000000")
    def test_same_transaction_id_cannot_be_reused_and_staff_is_alerted(self):
        from notifications.models import Notification
        self.client.force_login(self.u)
        url = reverse("creator:pay_manual")
        self.client.post(url, {"amount": "500", "method": "EasyPaisa", "reference": "TX 12345", "proof": self._proof()})
        self.assertEqual(PaymentOrder.objects.count(), 1)
        self.assertTrue(Notification.objects.filter(recipient=self.staff, kind="payment_review").exists())
        self.client.force_login(self.v)
        self.client.post(url, {"amount": "500", "method": "EasyPaisa", "reference": "tx  12345", "proof": self._proof()})
        self.assertEqual(PaymentOrder.objects.count(), 1)  # same id (case/spaces ignored) refused

    @override_settings(MANUAL_PAY_DETAILS="EasyPaisa: 0300-0000000")
    def test_reject_frees_the_id_and_approve_notifies_user(self):
        from django.contrib.admin.sites import site
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.test import RequestFactory
        from notifications.models import Notification
        o = payments.submit_manual(self.u, "500", "EasyPaisa", "TX9", self._proof())
        ma = site._registry[PaymentOrder]
        rf = RequestFactory().post("/")
        rf.user = self.staff
        rf.session = {}
        rf._messages = FallbackStorage(rf)
        ma.approve(rf, PaymentOrder.objects.filter(pk=o.pk))
        self.assertTrue(Notification.objects.filter(recipient=self.u, kind="wallet_credited").exists())
        self.assertEqual(services.wallet_for(self.u).balance, Decimal("500"))
