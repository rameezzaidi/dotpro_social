import io
import json
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from notifications.models import Notification
from verification import services as svc
from verification.models import IdentityVerification

from .tests_phase3 import mk

TMP = tempfile.mkdtemp()


def png():
    b = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(b, "PNG")
    return SimpleUploadedFile("id.png", b.getvalue(), "image/png")


def webm():
    return SimpleUploadedFile("c.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 30000, "video/webm")


def jpg():
    b = io.BytesIO()
    Image.new("RGB", (40, 30), "gray").save(b, "JPEG")
    return SimpleUploadedFile("s.jpg", b.getvalue(), "image/jpeg")


@override_settings(PRIVATE_MEDIA_ROOT=TMP, VERIFICATION_PURGE_FILES=True)
class VerificationTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.a, self.b = mk("alice@t.co"), mk("bob@t.co")
        self.staff = mk("staff@t.co", is_staff=True)
        self.client.force_login(self.a)

    # ---- helpers
    def start(self, user=None, number="42101-1234567-1", dt="cnic"):
        if user:
            self.client.force_login(user)
        return self.client.post(reverse("verification:start"), {"doc_type": dt, "id_number": number, "document": png()})

    def submit(self, v, steps=None, **over):
        r = self.client.get(reverse("verification:liveness", args=[v.pk]))
        self.assertEqual(r.status_code, 200)
        v.refresh_from_db()
        steps = steps or v.challenge
        meta = {"steps": [{"step": s, "confirmed": True, "ms": 1500} for s in steps], "assisted": True, "duration_ms": 9000, "max_faces": 1}
        data = {"token": over.get("token", v.challenge_token), "video": over.get("video", webm()), "selfie": jpg(), "meta": json.dumps(meta)}
        return self.client.post(reverse("verification:liveness", args=[v.pk]), data)

    def full(self, user=None, number="42101-1234567-1", dt="cnic"):
        self.start(user, number, dt)
        v = IdentityVerification.objects.get(user=user or self.a, status="draft")
        self.assertEqual(self.submit(v).json()["ok"], True)
        v.refresh_from_db()
        return v

    # ---- id rules
    def test_normalise(self):
        self.assertEqual(svc.normalise_id("cnic", "42101-1234567-1"), "4210112345671")
        with self.assertRaises(svc.IDError):
            svc.normalise_id("cnic", "123")
        self.assertEqual(svc.normalise_id("passport", "ab 1234567"), "AB1234567")

    def test_number_is_never_stored(self):
        self.start()
        v = IdentityVerification.objects.get()
        self.assertEqual(v.id_last4, "5671")
        self.assertNotIn("4210112345671", v.id_hash)
        self.assertEqual(len(v.id_hash), 64)

    def test_one_id_one_account(self):
        self.full()
        r = self.start(self.b)  # different account, same CNIC (different formatting)
        self.assertContains(r, "already verified or under review")
        self.assertFalse(IdentityVerification.objects.filter(user=self.b).exists())

    def test_same_number_other_doc_type_is_different_document(self):
        self.full(number="AB1234567", dt="passport")
        r = self.start(self.b, "AB1234567", "license")
        self.assertEqual(r.status_code, 302)

    def test_rejected_frees_the_id(self):
        v = self.full()
        self.client.force_login(self.staff)
        self.client.post(reverse("verification:review_action", args=[v.pk]), {"action": "reject", "note": "blurry"})
        self.client.force_login(self.b)
        self.assertEqual(self.start(self.b).status_code, 302)

    def test_user_cannot_start_twice(self):
        self.full()
        self.assertEqual(self.client.get(reverse("verification:start")).status_code, 302)

    def test_bad_document_rejected(self):
        r = self.client.post(reverse("verification:start"), {"doc_type": "cnic", "id_number": "4210112345671", "document": SimpleUploadedFile("x.png", b"not an image")})
        self.assertContains(r, "clear photo")

    def test_attempt_limit(self):
        for i in range(3):
            IdentityVerification.objects.create(user=self.a, doc_type="cnic", id_hash=f"h{i}", id_last4="0000", status="rejected")
        self.assertContains(self.start(), "Too many attempts")

    # ---- liveness
    def test_challenge_is_random_and_has_three_distinct_directions(self):
        seen = set()
        for _ in range(30):
            c = svc.new_challenge()
            self.assertEqual(c[0], "straight")
            self.assertEqual(len(set(c[1:])), 3)
            seen.add(tuple(c))
        self.assertGreater(len(seen), 5)

    def test_wrong_order_rejected(self):
        self.start()
        v = IdentityVerification.objects.get()
        self.client.get(reverse("verification:liveness", args=[v.pk]))
        v.refresh_from_db()
        wrong = list(reversed(v.challenge))
        r = self.submit(v, steps=wrong)
        self.assertEqual(r.status_code, 400)

    def test_old_token_cannot_be_replayed(self):
        self.start()
        v = IdentityVerification.objects.get()
        self.client.get(reverse("verification:liveness", args=[v.pk]))
        v.refresh_from_db()
        old = v.challenge_token
        self.client.get(reverse("verification:liveness", args=[v.pk]))  # new challenge replaces the old one
        v.refresh_from_db()
        r = self.submit(v, token=old)
        self.assertEqual(r.status_code, 400)

    def test_fake_video_rejected(self):
        self.start()
        v = IdentityVerification.objects.get()
        bad = SimpleUploadedFile("c.webm", b"hello" * 10000, "video/webm")
        self.assertEqual(self.submit(v, video=bad).status_code, 400)
        v.refresh_from_db()
        self.assertEqual(v.status, "draft")

    def test_other_user_cannot_use_my_draft(self):
        self.start()
        v = IdentityVerification.objects.get()
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("verification:liveness", args=[v.pk])).status_code, 404)

    # ---- review + files + badge
    def test_submit_notifies_staff_and_files_are_private(self):
        v = self.full()
        self.assertEqual(v.status, "pending")
        self.assertTrue(Notification.objects.filter(recipient=self.staff, kind="verification_submitted").exists())
        url = reverse("verification:file", args=[v.pk, "document"])
        self.assertEqual(self.client.get(url).status_code, 200)  # owner
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(url).status_code, 404)  # stranger
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertIn("no-store", self.client.get(url)["Cache-Control"])

    def test_only_staff_review(self):
        v = self.full()
        for url in (reverse("verification:review_list"), reverse("verification:review_detail", args=[v.pk])):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(reverse("verification:review_action", args=[v.pk]), {"action": "approve"}).status_code, 404)
        v.refresh_from_db()
        self.assertEqual(v.status, "pending")

    def test_approve_gives_badge_and_purges_files(self):
        v = self.full()
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("verification:review_detail", args=[v.pk])), "Approve")
        self.client.post(reverse("verification:review_action", args=[v.pk]), {"action": "approve"})
        self.a.refresh_from_db()
        v.refresh_from_db()
        self.assertTrue(self.a.is_verified)
        self.assertTrue(v.files_purged)
        self.assertFalse(v.document)
        self.assertTrue(Notification.objects.filter(recipient=self.a, kind="verification_approved").exists())
        self.client.force_login(self.b)
        self.assertContains(self.client.get(self.a.get_absolute_url()), "vbadge")

    def test_reject_needs_reason_and_notifies(self):
        v = self.full()
        self.client.force_login(self.staff)
        self.client.post(reverse("verification:review_action", args=[v.pk]), {"action": "reject", "note": ""})
        v.refresh_from_db()
        self.assertEqual(v.status, "pending")
        self.client.post(reverse("verification:review_action", args=[v.pk]), {"action": "reject", "note": "Photo is blurry"})
        n = Notification.objects.get(recipient=self.a, kind="verification_rejected")
        self.assertIn("blurry", n.text)

    def test_revoke_removes_badge(self):
        v = self.full()
        self.client.force_login(self.staff)
        self.client.post(reverse("verification:review_action", args=[v.pk]), {"action": "approve"})
        self.client.post(reverse("verification:review_action", args=[v.pk]), {"action": "revoke", "note": "fake"})
        self.a.refresh_from_db()
        self.assertFalse(self.a.is_verified)
