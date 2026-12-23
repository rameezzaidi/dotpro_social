import io
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from careers.models import Job, JobAlert
from network.models import Connection
from notifications.models import Notification

from .models import HashtagFollow, Post, PostTag, Story

U = get_user_model()


def png():
    b = io.BytesIO()
    Image.new("RGB", (40, 60), "#3366cc").save(b, "PNG")
    return SimpleUploadedFile("s.png", b.getvalue(), content_type="image/png")


def mk(email, first):
    return U.objects.create_user(email=email, password="x12345678", first_name=first, last_name="T")


class Phase27Tests(TestCase):
    def setUp(self):
        self.a, self.b, self.c = mk("a@t.com", "Au"), mk("b@t.com", "Bu"), mk("c@t.com", "Cu")

    # --- forgot password ---
    def test_password_reset_flow(self):
        r = self.client.post(reverse("accounts:password_reset"), {"email": "a@t.com"})
        self.assertRedirects(r, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        link = [l for l in mail.outbox[0].body.splitlines() if "/password/reset/" in l][0].strip()
        path = "/" + link.split("/", 3)[3]
        r = self.client.get(path, follow=True)
        r = self.client.post(r.request["PATH_INFO"], {"new_password1": "Br4nd-new-pass!", "new_password2": "Br4nd-new-pass!"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(U.objects.get(email="a@t.com").check_password("Br4nd-new-pass!"))

    def test_unknown_email_looks_the_same(self):
        r = self.client.post(reverse("accounts:password_reset"), {"email": "nobody@t.com"})
        self.assertRedirects(r, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_login_page_links_forgot(self):
        self.assertContains(self.client.get(reverse("accounts:login")), reverse("accounts:password_reset"))

    # --- google login ---
    def test_google_hidden_without_keys(self):
        self.assertNotContains(self.client.get(reverse("accounts:login")), "Continue with Google")
        r = self.client.get(reverse("accounts:google_start"))
        self.assertRedirects(r, reverse("accounts:login"))

    @override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="sec")
    def test_google_flow_creates_user(self):
        self.assertContains(self.client.get(reverse("accounts:login")), "Continue with Google")
        r = self.client.get(reverse("accounts:google_start"))
        self.assertIn("accounts.google.com", r["Location"])
        state = self.client.session["google_state"]

        class R:
            def __init__(self, d):
                self.d = d

            def json(self):
                return self.d

        with mock.patch("requests.post", return_value=R({"access_token": "t"})), mock.patch(
            "requests.get", return_value=R({"email": "new@g.com", "email_verified": True, "given_name": "Gina", "family_name": "G"})
        ):
            r = self.client.get(reverse("accounts:google_callback"), {"code": "x", "state": state})
        self.assertEqual(r.status_code, 302)
        u = U.objects.get(email="new@g.com")
        self.assertFalse(u.has_usable_password())
        self.assertEqual(int(self.client.session["_auth_user_id"]), u.pk)

    @override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="sec")
    def test_google_rejects_bad_state(self):
        self.client.get(reverse("accounts:google_start"))
        r = self.client.get(reverse("accounts:google_callback"), {"code": "x", "state": "wrong"})
        self.assertRedirects(r, reverse("accounts:login"))
        self.assertFalse(U.objects.filter(email="new@g.com").exists())

    # --- email notifications ---
    @override_settings(EMAIL_ENABLED=True, SITE_URL="https://x.test")
    def test_email_sent_and_opt_out(self):
        from notifications.services import notify

        notify(self.a, self.b, "connection_request")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://x.test", mail.outbox[0].body)
        self.a.email_notifications = False
        self.a.save()
        notify(self.a, self.c, "connection_request")
        self.assertEqual(len(mail.outbox), 1)

    def test_no_email_when_disabled(self):
        from notifications.services import notify

        notify(self.a, self.b, "connection_request")
        self.assertEqual(len(mail.outbox), 0)

    # --- job alerts ---
    def test_job_alert_notifies_matching_only(self):
        JobAlert.objects.create(user=self.a, keywords="python", workplace="remote")
        JobAlert.objects.create(user=self.c, keywords="welding")
        self.client.force_login(self.b)
        r = self.client.post(reverse("careers:job_new"), {"title": "Senior Python dev", "kind": "full_time", "workplace": "remote",
                             "location": "Karachi", "description": "Django work", "skills": "python,django", "currency": "PKR", "is_open": "on"})
        self.assertEqual(Job.objects.count(), 1, r.content[:300])
        self.assertTrue(Notification.objects.filter(recipient=self.a, kind="job_alert").exists())
        self.assertFalse(Notification.objects.filter(recipient=self.c, kind="job_alert").exists())

    def test_alert_crud(self):
        self.client.force_login(self.a)
        self.client.post(reverse("careers:alerts"), {"keywords": "react", "location": "", "kind": "", "workplace": ""})
        al = JobAlert.objects.get(user=self.a)
        self.client.post(reverse("careers:alert_action", args=[al.pk, "toggle"]))
        al.refresh_from_db()
        self.assertFalse(al.active)
        self.client.force_login(self.b)
        self.assertEqual(self.client.post(reverse("careers:alert_action", args=[al.pk, "delete"])).status_code, 404)
        self.client.force_login(self.a)
        self.client.post(reverse("careers:alert_action", args=[al.pk, "delete"]))
        self.assertFalse(JobAlert.objects.exists())

    # --- stories ---
    def _connect(self, x, y):
        Connection.objects.create(sender=x, receiver=y, status="accepted")

    def test_story_create_view_and_expiry(self):
        self.client.force_login(self.a)
        r = self.client.post(reverse("feed:story_new"), {"image": png(), "caption": "hi"})
        self.assertRedirects(r, reverse("feed:home"))
        st = Story.objects.get()
        self.assertContains(self.client.get(reverse("feed:home")), "Your story")
        self.assertContains(self.client.get(reverse("feed:story_view", args=[self.a.slug])), "story-slide")
        Story.objects.filter(pk=st.pk).update(created=timezone.now() - timedelta(hours=25))
        r = self.client.get(reverse("feed:story_view", args=[self.a.slug]))
        self.assertEqual(r.status_code, 302)  # expired

    def test_story_only_for_connections(self):
        Story.objects.create(user=self.a, image=png(), caption="x")
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("feed:story_view", args=[self.a.slug])).status_code, 404)
        self._connect(self.a, self.b)
        self.assertEqual(self.client.get(reverse("feed:story_view", args=[self.a.slug])).status_code, 200)
        self.assertEqual(self.a.stories.first().views.count(), 1)

    # --- hashtags ---
    def test_hashtag_follow_and_feed_boost(self):
        p = Post.objects.create(author=self.c, body="Learning #rustlang today")
        PostTag.objects.get_or_create(post=p, tag="rustlang")
        self.client.force_login(self.a)
        self.client.post(reverse("feed:tag_follow", args=["rustlang"]))
        self.assertTrue(HashtagFollow.objects.filter(user=self.a, tag="rustlang").exists())
        self.assertContains(self.client.get(reverse("feed:home")), "rustlang")
        self.assertContains(self.client.get(reverse("feed:tags")), "rustlang")
        self.client.post(reverse("feed:tag_follow", args=["rustlang"]))
        self.assertFalse(HashtagFollow.objects.exists())

    # --- ads & demo accounts ---
    def test_ads_off_by_default_and_on_with_keys(self):
        from django.template import Context, Template

        t = Template("{% load ads %}{% adsense_script %}{% adsense_unit %}")
        self.assertEqual(t.render(Context()).strip(), "")
        with override_settings(ADSENSE_CLIENT="ca-pub-1", ADSENSE_SLOT="22"):
            out = t.render(Context())
            self.assertIn("adsbygoogle", out)
            self.assertIn('data-ad-slot="22"', out)

    def test_secure_demo_accounts_command(self):
        from django.core.management import call_command

        adm = U.objects.create_user(email="admin@pronet.test", password="Admin@12345", is_staff=True)
        out = io.StringIO()
        call_command("secure_demo_accounts", stdout=out)
        adm.refresh_from_db()
        self.assertFalse(adm.check_password("Admin@12345"))
        self.assertIn("new password", out.getvalue())


class StoryVideoTests(TestCase):
    def setUp(self):
        self.a = mk("sv@t.com", "Sv")
        self.client.force_login(self.a)

    def test_video_story_ok_and_validation(self):
        v = SimpleUploadedFile("c.mp4", b"\x00" * 2048, content_type="video/mp4")
        r = self.client.post(reverse("feed:story_new"), {"video": v, "caption": "clip"})
        self.assertRedirects(r, reverse("feed:home"))
        self.assertTrue(Story.objects.get().is_video)
        self.assertContains(self.client.get(reverse("feed:story_view", args=[self.a.slug])), "<video")
        big = SimpleUploadedFile("b.mp4", b"\x00" * (5 * 1024 * 1024), content_type="video/mp4")
        self.client.post(reverse("feed:story_new"), {"video": big})
        self.assertEqual(Story.objects.count(), 1)
        bad = SimpleUploadedFile("x.exe", b"MZ", content_type="video/mp4")
        self.client.post(reverse("feed:story_new"), {"video": bad})
        self.assertEqual(Story.objects.count(), 1)
        self.client.post(reverse("feed:story_new"), {"caption": "nothing"})
        self.assertEqual(Story.objects.count(), 1)
