import io
import shutil
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from feed.models import Post, PostMedia
from growth import services as gsvc
from growth.models import GithubAccount

TMP = tempfile.mkdtemp()
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
PDF = b"%PDF-1.4\n" + b"0" * 64
ZIP = b"PK\x03\x04" + b"0" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"0" * 64


def up(name, data, ct="application/octet-stream"):
    return SimpleUploadedFile(name, data, content_type=ct)


@override_settings(MEDIA_ROOT=TMP)
class AttachTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.u = User.objects.create_user(email="m@t.t", password="pw12345!x", first_name="Mia", last_name="T")
        self.client.force_login(self.u)

    def post(self, body="", files=()):
        return self.client.post(reverse("feed:post_create"), {"body": body, "files": list(files)})

    def test_all_kinds_saved_and_rendered(self):
        self.post("with files", [up("a.png", PNG), up("deck.pptx", ZIP), up("r.pdf", PDF), up("v.mp4", MP4)])
        p = Post.objects.get()
        self.assertEqual(sorted(m.kind for m in p.media.all()), ["document", "document", "image", "video"])
        html = self.client.get(p.get_absolute_url()).content.decode()
        self.assertIn("<video", html)
        self.assertIn("pm-pptx", html)
        self.assertIn("deck.pptx", html)
        self.assertIn("pm-grid", html)

    def test_attachment_only_post(self):
        self.post("", [up("r.pdf", PDF)])
        self.assertEqual(Post.objects.count(), 1)

    def test_empty_post_rejected(self):
        self.post("", [])
        self.assertEqual(Post.objects.count(), 0)

    def test_bad_type_and_fake_content_rejected(self):
        self.post("x", [up("evil.exe", b"MZ" + b"0" * 30)])
        self.post("x", [up("fake.pdf", b"not really a pdf at all")])
        self.post("x", [up("page.html", b"<script>alert(1)</script>")])
        self.assertEqual(Post.objects.count(), 0)

    def test_too_many_files(self):
        self.post("x", [up("a%d.png" % i, PNG) for i in range(9)])
        self.assertEqual(Post.objects.count(), 0)

    @override_settings(MAX_DOC_MB=0)
    def test_size_limit(self):
        self.post("x", [up("r.pdf", PDF)])
        self.assertEqual(Post.objects.count(), 0)

    def test_media_file_removed_with_post(self):
        self.post("x", [up("r.pdf", PDF)])
        m = PostMedia.objects.get()
        path = m.file.path
        import os
        self.assertTrue(os.path.exists(path))
        self.client.post(reverse("feed:post_delete", args=[Post.objects.get().pk]))
        self.assertFalse(os.path.exists(path))


PROFILE = {"id": 4242, "login": "octocat", "name": "Octo Cat", "type": "User", "avatar_url": "https://avatars.githubusercontent.com/u/4242", "html_url": "https://github.com/octocat", "public_repos": 8, "followers": 12, "bio": ""}


class GithubAccountTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user(email="g@t.t", password="pw12345!x", first_name="Gina", last_name="T")
        self.client.force_login(self.u)

    def start(self, q="octocat"):
        with mock.patch.object(gsvc, "_gh_get", return_value=dict(PROFILE)):
            return self.client.post(reverse("growth:github_account"), {"action": "start", "q": q})

    def test_code_flow(self):
        self.start()
        acc = GithubAccount.objects.get()
        self.assertFalse(acc.verified)
        self.assertTrue(acc.verify_code.startswith("pronet-"))
        with mock.patch.object(gsvc, "_gh_get", return_value=dict(PROFILE)):   # code not in bio yet
            r = self.client.post(reverse("growth:github_account"), {"action": "verify"})
        self.assertContains(r, "not found")
        acc.refresh_from_db()
        self.assertFalse(acc.verified)
        with mock.patch.object(gsvc, "_gh_get", side_effect=lambda path: dict(PROFILE, bio="hi " + acc.verify_code) if path.startswith("/users/octocat") and "repos" not in path else [{"stargazers_count": 5, "language": "Python"}]):
            self.client.post(reverse("growth:github_account"), {"action": "verify"})
        acc.refresh_from_db()
        self.assertTrue(acc.verified)
        self.assertEqual((acc.stars, acc.top_languages), (5, "Python"))
        page = self.client.get(self.u.get_absolute_url()).content.decode()
        self.assertIn("gh-chip", page)

    def test_cannot_steal_verified_account(self):
        other = User.objects.create_user(email="o@t.t", password="pw12345!x", first_name="Ola", last_name="T")
        GithubAccount.objects.create(user=other, login="octocat", github_id=4242, verified=True, method="oauth")
        r = self.start()
        self.assertContains(r, "already linked")
        self.assertFalse(GithubAccount.objects.filter(user=self.u).exists())

    def test_organization_rejected(self):
        with mock.patch.object(gsvc, "_gh_get", return_value=dict(PROFILE, type="Organization")):
            r = self.client.post(reverse("growth:github_account"), {"action": "start", "q": "octocat"})
        self.assertContains(r, "organization")

    def test_disconnect(self):
        self.start()
        self.client.post(reverse("growth:github_account"), {"action": "disconnect"})
        self.assertFalse(GithubAccount.objects.exists())

    def test_oauth_state_checked(self):
        r = self.client.get(reverse("growth:github_oauth_callback"), {"code": "x", "state": "bad"}, follow=True)
        self.assertFalse(GithubAccount.objects.exists())
        self.assertEqual(r.status_code, 200)
