import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from network.models import Connection

from .models import Message

U = get_user_model()
TMP = tempfile.mkdtemp()


def png(size=(40, 30)):
    b = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(b, "PNG")
    return b.getvalue()


@override_settings(PRIVATE_MEDIA_ROOT=TMP)
class ChatAttachmentTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.a = U.objects.create_user(email="a@t.com", password="x12345678", first_name="A", last_name="T")
        self.b = U.objects.create_user(email="b@t.com", password="x12345678", first_name="B", last_name="T")
        self.c = U.objects.create_user(email="c@t.com", password="x12345678", first_name="C", last_name="T")
        Connection.objects.create(sender=self.a, receiver=self.b, status="accepted")
        self.url = reverse("chat:send", args=[self.b.pk])
        self.client.force_login(self.a)

    def send(self, f, body="", ajax=True):
        h = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"} if ajax else {}
        return self.client.post(self.url, {"body": body, "file": f}, **h)

    def test_photo_only_message(self):
        r = self.send(SimpleUploadedFile("pic.png", png(), "image/png"))
        self.assertEqual(r.status_code, 200)
        m = Message.objects.get()
        self.assertEqual((m.body, m.attachment_kind, m.attachment_name), ("", "image", "pic.png"))
        self.assertIn("msg-img", r.json()["html"])

    def test_document_with_text(self):
        r = self.send(SimpleUploadedFile("cv.pdf", b"%PDF-1.4 hello", "application/pdf"), "my cv")
        self.assertEqual(r.status_code, 200)
        m = Message.objects.get()
        self.assertEqual((m.body, m.attachment_kind), ("my cv", "file"))
        self.assertIn("msg-file", r.json()["html"])

    def test_bad_files_rejected(self):
        for name, data in [("a.exe", b"MZ"), ("a.html", b"<script>"), ("a.svg", b"<svg/>"), ("a.png", b"not an image"),
                           ("a.pdf", b"nope"), ("a.docx", b"nope"), ("big.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024)), ("e.pdf", b"")]:
            r = self.send(SimpleUploadedFile(name, data))
            self.assertEqual(r.status_code, 400, name)
        self.assertEqual(Message.objects.count(), 0)

    def test_only_participants_can_open_and_headers_safe(self):
        self.send(SimpleUploadedFile("pic.png", png(), "image/png"))
        self.send(SimpleUploadedFile("r.pdf", b"%PDF-1.4 x", "application/pdf"))
        img, doc = Message.objects.order_by("id")
        r = self.client.get(reverse("chat:attachment", args=[img.pk]))
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/png"))
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        r = self.client.get(reverse("chat:attachment", args=[doc.pk]))
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(r["Content-Type"], "application/octet-stream")
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("chat:attachment", args=[img.pk])).status_code, 200)
        self.client.force_login(self.c)
        self.assertEqual(self.client.get(reverse("chat:attachment", args=[img.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("chat:attachment", args=[img.pk])).status_code, 302)

    def test_stranger_request_attachment_hidden_until_accepted(self):
        self.client.force_login(self.c)
        r = self.client.post(reverse("chat:send", args=[self.b.pk]), {"body": "hi", "file": SimpleUploadedFile("p.png", png(), "image/png")}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 200)
        m = Message.objects.get()
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("chat:attachment", args=[m.pk])).status_code, 404)
        html = self.client.get(reverse("chat:thread", args=[self.c.pk])).content.decode()
        self.assertIn("Attachment hidden", html)
        self.assertNotIn(reverse("chat:attachment", args=[m.pk]), html)
        self.client.post(reverse("chat:accept", args=[self.c.pk]))
        self.assertEqual(self.client.get(reverse("chat:attachment", args=[m.pk])).status_code, 200)

    def test_inbox_preview_for_file_only(self):
        self.send(SimpleUploadedFile("pic.png", png(), "image/png"))
        html = self.client.get(reverse("chat:inbox")).content.decode()
        self.assertIn("Sent a photo", html)

    def test_thread_page_has_attach_input(self):
        html = self.client.get(reverse("chat:thread", args=[self.b.pk])).content.decode()
        self.assertIn('id="chat-file"', html)
        self.assertIn('enctype="multipart/form-data"', html)
