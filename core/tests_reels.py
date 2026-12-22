import os
import shutil
import subprocess
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from careers.models import Company
from feed import video
from feed.models import MediaView, Mention, Poll, PollVote, Post, PostMedia
from notifications.models import Notification

TMP = tempfile.mkdtemp()


def mk(email, first):
    return User.objects.create_user(email=email, password="pw12345!x", first_name=first, last_name="T")


def make_video(ext, seconds=2, size="160x120"):
    out = os.path.join(TMP, "clip." + ext)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=%s:size=%s:rate=15" % (seconds, size), "-pix_fmt", "yuv420p", out], capture_output=True, check=True)
    return out


def upload(path, name=None):
    with open(path, "rb") as fh:
        return SimpleUploadedFile(name or os.path.basename(path), fh.read(), content_type="application/octet-stream")


@override_settings(MEDIA_ROOT=TMP, VIDEO_PROCESS_ASYNC=False)
class VideoReelTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.a, self.b = mk("a@t.t", "Alice"), mk("b@t.t", "Bobby")
        self.client.force_login(self.a)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not video.available():
            raise cls.skipTest(cls, "ffmpeg not installed")

    def post_files(self, *files, body="clip"):
        return self.client.post(reverse("feed:post_create"), {"body": body, "files": list(files)})

    def test_mp4_gets_poster_and_duration(self):
        self.post_files(upload(make_video("mp4")))
        m = PostMedia.objects.get()
        self.assertEqual((m.kind, m.status, m.ext), ("video", "ready", "mp4"))
        self.assertTrue(m.poster)
        self.assertGreater(m.duration, 1)

    def test_other_formats_are_converted_to_mp4(self):
        for ext in ("avi", "mkv", "mov", "flv", "wmv", "3gp", "mpg"):
            try:
                path = make_video(ext)
            except subprocess.CalledProcessError:
                continue    # this ffmpeg build cannot write that container
            self.post_files(upload(path), body=ext)
        self.assertTrue(PostMedia.objects.exists())
        for m in PostMedia.objects.all():
            self.assertEqual((m.ext, m.status), ("mp4", "ready"), m.name)
            self.assertTrue(m.file.name.endswith(".mp4"))

    def test_unique_views(self):
        self.post_files(upload(make_video("mp4")))
        m = PostMedia.objects.get()
        url = reverse("feed:media_view", args=[m.pk])
        self.assertEqual(self.client.post(url).json()["views"], 0)          # author does not count
        self.client.force_login(self.b)
        for _ in range(3):
            self.assertEqual(self.client.post(url).json()["views"], 1)      # same person: still one
        c = mk("c@t.t", "Cara")
        self.client.force_login(c)
        self.assertEqual(self.client.post(url).json()["views"], 2)
        self.assertEqual(MediaView.objects.count(), 2)

    def test_reel_flow(self):
        r = self.client.post(reverse("feed:reel_new"), {"video": upload(make_video("mp4")), "caption": "Hi #reels @%s" % self.b.slug})
        self.assertEqual(r.status_code, 302)
        p = Post.objects.get()
        self.assertTrue(p.is_reel)
        self.assertEqual(Mention.objects.filter(post=p, user=self.b).count(), 1)
        page = self.client.get(reverse("feed:reels")).content.decode()
        self.assertIn('class="reel"', page)
        self.assertIn("/tags/reels/", page)
        self.assertNotIn("reel-wait", page)
        # reels stay out of the normal feed
        home = self.client.get(reverse("feed:home"), {"scope": "all"}).content.decode()
        self.assertNotIn(p.get_absolute_url(), home)

    @override_settings(MAX_REEL_SECONDS=1)
    def test_reel_too_long_rejected(self):
        self.client.post(reverse("feed:reel_new"), {"video": upload(make_video("mp4", seconds=4))})
        self.assertEqual(Post.objects.count(), 0)

    def test_reel_rejects_non_video(self):
        self.client.post(reverse("feed:reel_new"), {"video": SimpleUploadedFile("a.pdf", b"%PDF-1.4" + b"0" * 40)})
        self.assertEqual(Post.objects.count(), 0)


class PollTests(TestCase):
    def setUp(self):
        self.a, self.b = mk("a@t.t", "Alice"), mk("b@t.t", "Bobby")
        self.client.force_login(self.a)

    def create(self, body="Tabs or spaces?", opts=("Tabs", "Spaces"), days="3"):
        return self.client.post(reverse("feed:post_create"), {"body": body, "poll_option": list(opts), "poll_days": days})

    def test_create_vote_results(self):
        self.create()
        p = Post.objects.get()
        poll = p.poll
        self.assertEqual(poll.options.count(), 2)
        self.client.force_login(self.b)
        page = self.client.get(p.get_absolute_url()).content.decode()
        self.assertIn("poll-opt", page)                                      # not voted yet: buttons, no results
        opt = poll.options.first()
        self.client.post(reverse("feed:poll_vote", args=[p.pk]), {"option": opt.pk})
        self.client.post(reverse("feed:poll_vote", args=[p.pk]), {"option": poll.options.last().pk})   # second vote ignored
        self.assertEqual(PollVote.objects.filter(poll=poll).count(), 1)
        page = self.client.get(p.get_absolute_url()).content.decode()
        self.assertIn("poll-row", page)
        self.assertIn("100%", page)

    def test_validation(self):
        self.create(opts=("Only one", ""))
        self.create(body="", opts=("A", "B"))
        self.create(opts=("Same", "same"))
        self.assertEqual(Post.objects.count(), 0)
        self.create(opts=("A", "B", "", ""))
        self.assertEqual(Post.objects.count(), 1)

    def test_closed_poll_rejects_votes(self):
        from datetime import timedelta

        from django.utils import timezone

        self.create()
        p = Post.objects.get()
        Poll.objects.filter(post=p).update(ends_at=timezone.now() - timedelta(hours=1))
        self.client.force_login(self.b)
        self.client.post(reverse("feed:poll_vote", args=[p.pk]), {"option": p.poll.options.first().pk})
        self.assertEqual(PollVote.objects.count(), 0)
        self.assertIn("Poll ended", self.client.get(p.get_absolute_url()).content.decode())


class CompanyMentionTests(TestCase):
    def setUp(self):
        self.a, self.b = mk("a@t.t", "Alice"), mk("b@t.t", "Bobby")
        self.co = Company.objects.create(owner=self.b, name="Nexora Labs")
        self.client.force_login(self.a)

    def test_page_mention_notifies_admins_and_links(self):
        self.client.post(reverse("feed:post_create"), {"body": "<p>Thanks @%s for the support!</p>" % self.co.slug})
        p = Post.objects.get()
        self.assertEqual(Mention.objects.filter(post=p, company=self.co).count(), 1)
        n = Notification.objects.get(kind="page_mention")
        self.assertEqual(n.recipient, self.b)
        html = self.client.get(p.get_absolute_url()).content.decode()
        self.assertIn("page-mention", html)
        self.assertIn(self.co.get_absolute_url(), html)

    def test_lookup_returns_pages(self):
        r = self.client.get(reverse("feed:mentions"), {"q": "Nex"}).json()
        self.assertTrue(any(i.get("page") and i["slug"] == self.co.slug for i in r["items"]))
