import io
import shutil
import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import Skill, User
from hire import matching
from hire.models import FreelanceProfile, Gig, GigInvite
from moderation.services import block_user
from notifications.models import Notification
from proof.models import Certification, Project, ProjectImage

TMP = tempfile.mkdtemp()


def mk(email, first):
    return User.objects.create_user(email=email, password="pw12345!x", first_name=first, last_name="T")


def png(name="a.png", size=(40, 30)):
    b = io.BytesIO()
    Image.new("RGB", size, (20, 90, 200)).save(b, "PNG")
    return SimpleUploadedFile(name, b.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=TMP)
class ShowcaseTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.a, self.b = mk("a@t.t", "Ann"), mk("b@t.t", "Bob")
        self.client.force_login(self.a)

    def test_project_with_cover_and_gallery(self):
        r = self.client.post(reverse("proof:item_add", args=["project"]), {
            "title": "Shop", "role": "Lead dev", "client": "Acme", "description": "<p>Built it</p>", "skills": "Django, React",
            "cover": png("c.png"), "gallery": [png("1.png"), png("2.png")],
        })
        p = Project.objects.get(title="Shop")
        self.assertRedirects(r, p.get_absolute_url())
        self.assertTrue(p.cover)
        self.assertEqual(p.images.count(), 2)
        page = self.client.get(p.get_absolute_url()).content.decode()
        for t in ("Shop", "Lead dev", "Acme", "Django"):
            self.assertIn(t, page)
        self.assertIn("Project showcase", self.client.get(self.a.get_absolute_url()).content.decode())

    def test_bad_uploads_rejected(self):
        bad = SimpleUploadedFile("x.png", b"not an image at all", content_type="image/png")
        r = self.client.post(reverse("proof:item_add", args=["project"]), {"title": "T", "gallery": [bad]})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Project.objects.exists())
        exe = SimpleUploadedFile("x.exe", b"MZ....", content_type="application/octet-stream")
        r = self.client.post(reverse("proof:item_add", args=["certification"]), {"name": "C", "file": exe})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Certification.objects.exists())

    def test_gallery_limit_and_delete(self):
        p = Project.objects.create(user=self.a, title="P")
        for _ in range(8):
            ProjectImage.objects.create(project=p, image=png())
        r = self.client.post(reverse("proof:item_edit", args=["project", p.pk]), {"title": "P", "gallery": [png()]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(p.images.count(), 8)
        im = p.images.first()
        self.client.post(reverse("proof:project_image_delete", args=[p.pk, im.pk]))
        self.assertEqual(p.images.count(), 7)
        self.client.force_login(self.b)      # not the owner
        self.client.post(reverse("proof:project_image_delete", args=[p.pk, p.images.first().pk]))
        self.assertEqual(p.images.count(), 7)

    def test_certificate_image_pdf_and_expiry(self):
        r = self.client.post(reverse("proof:item_add", args=["certification"]), {
            "name": "AWS SA", "issuer": "Amazon", "issued": "2023-01-01", "expires": "2024-01-01", "credential_id": "X1", "file": png("cert.png")})
        c = Certification.objects.get(name="AWS SA")
        self.assertRedirects(r, c.get_absolute_url())
        self.assertTrue(c.is_expired)
        self.assertIn("Expired", self.client.get(c.get_absolute_url()).content.decode())
        pdf = SimpleUploadedFile("c.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        self.client.post(reverse("proof:item_add", args=["certification"]), {"name": "PDF cert", "file": pdf})
        c2 = Certification.objects.get(name="PDF cert")
        self.assertTrue(c2.is_pdf)
        self.assertFalse(c2.is_expired)
        self.assertIn(c2.file.url, self.client.get(c2.get_absolute_url()).content.decode())
        r = self.client.post(reverse("proof:item_add", args=["certification"]), {"name": "Bad", "issued": "2024-05-01", "expires": "2024-01-01"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Certification.objects.filter(name="Bad").exists())

    def test_visibility_rules(self):
        p = Project.objects.create(user=self.a, title="Secret")
        c = Certification.objects.create(user=self.a, name="Cert")
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 200)
        self.a.profile_visibility = "connections"
        self.a.save()
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 404)
        self.a.profile_visibility = "everyone"
        self.a.save()
        block_user(self.a, self.b)
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 302)


class FreelanceTests(TestCase):
    def setUp(self):
        self.finder, self.fl, self.fl2, self.other = mk("fi@t.t", "Finder"), mk("fl@t.t", "Free"), mk("f2@t.t", "Free2"), mk("o@t.t", "Other")
        for u, sk in ((self.fl, ["Django", "React"]), (self.fl2, ["Photoshop"]), (self.other, ["Django"])):
            for s in sk:
                Skill.objects.create(user=u, name=s)
        FreelanceProfile.objects.create(user=self.fl, headline="Web dev", rate=1500)
        FreelanceProfile.objects.create(user=self.fl2, headline="Designer")
        FreelanceProfile.objects.create(user=self.other, available=False)
        self.gig = Gig.objects.create(client=self.finder, title="Need site", description="<p>x</p>", skills="django, react", budget=Decimal("5000"), days=7)

    def test_matching_both_ways(self):
        m = matching.matching_gigs(self.fl)
        self.assertEqual([g.pk for g, _p, _h in m], [self.gig.pk])
        self.assertEqual(m[0][1], 100)
        self.assertEqual(matching.matching_gigs(self.fl2), [])
        people = matching.matching_freelancers(self.gig)
        self.assertEqual([f.user_id for f, _p, _h in people], [self.fl.pk])     # busy and unrelated ones are left out
        self.assertEqual(matching.suggestions_for_finder(self.finder)[0][0].user_id, self.fl.pk)
        self.assertEqual(matching.matching_gigs(self.finder), [])               # never your own gigs

    def test_blocked_and_restricted_excluded(self):
        block_user(self.finder, self.fl)
        self.assertEqual(matching.matching_freelancers(self.gig), [])
        self.assertEqual(matching.matching_gigs(self.fl), [])

    def test_posting_gig_notifies_matches(self):
        self.client.force_login(self.finder)
        self.client.post(reverse("hire:gig_new"), {"title": "Another", "description": "<p>d</p>", "skills": "Django", "budget": "2000", "days": 5})
        self.assertTrue(Notification.objects.filter(recipient=self.fl, kind="gig_match").exists())
        self.assertFalse(Notification.objects.filter(recipient=self.fl2, kind="gig_match").exists())

    def test_going_available_notifies_finders_once_a_day(self):
        fp = FreelanceProfile.objects.get(user=self.other)
        self.client.force_login(self.other)
        self.client.post(reverse("hire:freelance_toggle"))
        fp.refresh_from_db()
        self.assertTrue(fp.available)
        self.assertEqual(Notification.objects.filter(recipient=self.finder, kind="freelancer_match").count(), 1)
        self.assertEqual(matching.notify_finders(fp), 0)                         # throttled
        fp.last_alert = timezone.now() - timedelta(days=2)
        self.assertEqual(matching.notify_finders(fp), 1)

    def test_invite_flow(self):
        self.client.force_login(self.finder)
        url = reverse("hire:invite", args=[self.gig.pk, self.fl.pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(GigInvite.objects.count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.fl, kind="gig_invite").count(), 1)
        self.client.force_login(self.other)                                      # only the client can invite
        self.assertEqual(self.client.post(reverse("hire:invite", args=[self.gig.pk, self.fl.pk])).status_code, 404)
        self.client.force_login(self.finder)                                     # busy people cannot be invited
        self.assertEqual(self.client.post(reverse("hire:invite", args=[self.gig.pk, self.other.pk])).status_code, 404)

    def test_pages(self):
        self.client.force_login(self.fl)
        page = self.client.get(reverse("hire:hunt")).content.decode()
        self.assertIn("Need site", page)
        self.assertIn("100%", page)
        self.assertIn("Active freelancer", self.client.get(self.fl.get_absolute_url()).content.decode())
        self.assertNotIn("Active freelancer", self.client.get(self.other.get_absolute_url()).content.decode())
        self.assertIn("Projects for you", self.client.get(reverse("feed:home")).content.decode())
        self.client.force_login(self.finder)
        fr = self.client.get(reverse("hire:freelancers")).content.decode()
        self.assertIn("Free", fr)
        self.assertNotIn(self.other.get_absolute_url(), fr)                      # busy
        self.assertIn("Suggested freelancers", self.client.get(self.gig.get_absolute_url()).content.decode())
        self.assertIn("Suggested freelancers", self.client.get(reverse("hire:mine")).content.decode())
        self.assertIn("Freelancers for your gig", self.client.get(reverse("feed:home")).content.decode())
        self.assertIn("Invite to a gig", self.client.get(self.fl.get_absolute_url()).content.decode())

    def test_status_form_and_toggle(self):
        self.client.force_login(self.fl2)
        self.client.post(reverse("hire:freelance_me"), {"headline": "UI designer", "rate": "2000"})   # unchecked box = busy
        fp = FreelanceProfile.objects.get(user=self.fl2)
        self.assertFalse(fp.available)
        self.assertEqual(fp.rate, 2000)
        self.client.post(reverse("hire:freelance_toggle"), {"next": "https://evil.example/"})
        fp.refresh_from_db()
        self.assertTrue(fp.available)
        r = self.client.post(reverse("hire:freelance_toggle"), {"next": "https://evil.example/"})
        self.assertTrue(r["Location"].startswith("/"))
