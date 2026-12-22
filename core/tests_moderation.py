import io
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from feed.models import Comment, Post
from moderation import services as svc
from moderation.models import Appeal, ModLog, Report, Sanction, UserBlock
from network.models import Connection
from notifications.models import Notification

from .tests_phase3 import mk

TMP = tempfile.mkdtemp()


def png():
    b = io.BytesIO()
    Image.new("RGB", (30, 30), "white").save(b, "PNG")
    return SimpleUploadedFile("e.png", b.getvalue(), "image/png")


@override_settings(PRIVATE_MEDIA_ROOT=TMP)
class ModerationTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.a, self.b, self.c, self.d = mk("alice@t.co"), mk("bob@t.co"), mk("carol@t.co"), mk("dave@t.co")
        self.mod = mk("mod@t.co", is_staff=True)
        self.mod2 = mk("mod2@t.co", is_staff=True)
        self.post = Post.objects.create(author=self.b, body="Buy cheap followers now")
        self.client.force_login(self.a)

    def login(self, u):
        self.client.force_login(u)
        return self.client

    def ban_like(self, user, kind, days=None, actor=None):
        return svc.apply_sanction(user, kind, "spam", "Posting spam links", actor or self.mod, days=days)

    # ------------------------------------------------------------ reports
    def test_report_flow_and_dedupe(self):
        r = self.client.post(reverse("moderation:report", args=["post", self.post.pk]), {"reason": "spam", "details": "ad"})
        self.assertEqual(r.status_code, 302)
        rep = Report.objects.get()
        self.assertEqual((rep.target_user, rep.target_key, rep.status), (self.b, f"post:{self.post.pk}", "open"))
        self.client.post(reverse("moderation:report", args=["post", self.post.pk]), {"reason": "spam"})
        self.assertEqual(Report.objects.count(), 1)  # same person, same post: one open report

    def test_cannot_report_self_staff_or_bad_reason(self):
        self.assertIsNotNone(svc.create_report(self.b, "post", self.post, "spam")[1])
        self.assertIsNotNone(svc.create_report(self.a, "user", self.mod, "spam")[1])
        self.assertIsNotNone(svc.create_report(self.a, "post", self.post, "nonsense")[1])
        self.assertEqual(Report.objects.count(), 0)

    def test_daily_report_limit(self):
        with self.settings(MODERATION_MAX_REPORTS_PER_DAY=2):
            for i in range(3):
                p = Post.objects.create(author=self.b, body=f"p{i}")
                _r, err = svc.create_report(self.a, "post", p, "spam")
            self.assertIsNotNone(err)
            self.assertEqual(Report.objects.count(), 2)

    def test_reporter_weight_follows_track_record(self):
        base = svc.reporter_weight(self.a)
        for i in range(3):
            p = Post.objects.create(author=self.b, body=f"x{i}")
            rep, _e = svc.create_report(self.a, "post", p, "spam")
            rep.status = "dismissed"
            rep.save()
        self.assertLess(svc.reporter_weight(self.a), base)
        for i in range(8):
            p = Post.objects.create(author=self.b, body=f"y{i}")
            rep, _e = svc.create_report(self.c, "post", p, "spam")
            rep.status = "upheld"
            rep.save()
        self.assertGreater(svc.reporter_weight(self.c), base)
        self.assertLessEqual(svc.reporter_weight(self.c), 2.0)

    def test_autohide_needs_enough_credible_reporters(self):
        svc.create_report(self.a, "post", self.post, "spam")
        svc.create_report(self.c, "post", self.post, "spam")
        self.post.refresh_from_db()
        self.assertEqual(self.post.mod_state, "")
        svc.create_report(self.d, "post", self.post, "spam")
        self.post.refresh_from_db()
        self.assertEqual(self.post.mod_state, "review")
        # hidden for others, still visible to the author and to staff
        self.assertEqual(self.client.get(reverse("feed:post_detail", args=[self.post.pk])).status_code, 404)
        self.assertEqual(self.login(self.b).get(reverse("feed:post_detail", args=[self.post.pk])).status_code, 200)
        self.assertEqual(self.login(self.mod).get(reverse("feed:post_detail", args=[self.post.pk])).status_code, 200)
        self.assertTrue(Notification.objects.filter(recipient=self.mod, kind="mod_autohide").exists())

    def test_dismiss_restores_hidden_post_and_lowers_reporters(self):
        for u in (self.a, self.c, self.d):
            svc.create_report(u, "post", self.post, "spam")
        rep = Report.objects.filter(reporter=self.a).get()
        self.login(self.mod).post(reverse("moderation:report_decide", args=[rep.pk]), {"action": "dismiss"})
        self.post.refresh_from_db()
        self.assertEqual(self.post.mod_state, "")
        self.assertEqual(set(Report.objects.values_list("status", flat=True)), {"dismissed"})

    def test_uphold_with_suspension_closes_all_reports(self):
        for u in (self.a, self.c):
            svc.create_report(u, "post", self.post, "spam")
        rep = Report.objects.filter(reporter=self.a).get()
        resp = self.login(self.mod).post(reverse("moderation:report_decide", args=[rep.pk]), {
            "action": "suspend", "days": "7", "rule": "spam", "reason": "Repeated spam", "remove_content": "1"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(set(Report.objects.values_list("status", flat=True)), {"upheld"})
        self.post.refresh_from_db()
        self.b.refresh_from_db()
        self.assertEqual((self.post.mod_state, self.b.restriction), ("removed", "suspend"))
        s = Sanction.objects.get()
        self.assertEqual(s.issued_by, self.mod)
        self.assertEqual(Notification.objects.filter(kind="mod_report_done").count(), 2)
        self.assertTrue(Notification.objects.filter(recipient=self.b, kind="mod_suspend").exists())
        self.assertTrue(ModLog.objects.filter(action="sanction:suspend").exists())

    def test_notifications_come_from_the_system_not_a_moderator(self):
        self.ban_like(self.b, "suspend", 3)
        n = Notification.objects.get(recipient=self.b, kind="mod_suspend")
        self.assertEqual(n.actor.email, svc.SYSTEM_EMAIL)
        self.assertNotEqual(n.actor, self.mod)

    # ------------------------------------------------------------ blocks
    def test_block_hides_both_ways(self):
        Connection.objects.create(sender=self.a, receiver=self.b, status="accepted")
        self.client.post(reverse("moderation:block", args=[self.b.pk]))
        self.assertTrue(UserBlock.objects.filter(blocker=self.a, blocked=self.b).exists())
        self.assertFalse(Connection.objects.exists())  # connection removed
        feed = self.client.get(reverse("feed:home") + "?scope=all")
        self.assertNotContains(feed, "Buy cheap followers")
        self.assertContains(self.client.get(self.b.get_absolute_url()), "You blocked")
        self.assertEqual(self.client.get(reverse("feed:post_detail", args=[self.post.pk])).status_code, 404)
        # the blocked person sees nothing of me either
        c = self.login(self.b)
        self.assertEqual(c.get(self.a.get_absolute_url()).status_code, 404)
        self.assertEqual(c.get(reverse("chat:thread", args=[self.a.pk])).status_code, 404)
        c.post(reverse("network:connect", args=[self.a.pk]))
        self.assertFalse(Connection.objects.exists())

    def test_block_removes_from_search_and_stops_alerts(self):
        self.client.post(reverse("moderation:block", args=[self.b.pk]))
        self.assertContains(self.client.get(reverse("accounts:search") + "?q=Bob"), "No matching people")
        from notifications.services import notify

        self.assertIsNone(notify(self.a, self.b, "profile_view"))
        self.client.post(reverse("moderation:unblock", args=[self.b.pk]))
        self.assertNotContains(self.client.get(reverse("accounts:search") + "?q=Bob"), "No matching people")

    def test_cannot_block_self_or_staff(self):
        self.client.post(reverse("moderation:block", args=[self.a.pk]))
        self.client.post(reverse("moderation:block", args=[self.mod.pk]))
        self.assertEqual(UserBlock.objects.count(), 0)

    # ------------------------------------------------------------ sanctions + access
    def test_warning_shows_banner_until_acknowledged(self):
        s = self.ban_like(self.a, "warning")
        self.assertContains(self.client.get(reverse("feed:home")), "You received a warning")
        self.client.post(reverse("moderation:warning_ack", args=[s.pk]))
        self.assertNotContains(self.client.get(reverse("feed:home")), "You received a warning")

    def test_read_only_mode_blocks_writes_but_not_reading(self):
        self.ban_like(self.a, "limit", 3)
        self.assertEqual(self.client.get(reverse("feed:home")).status_code, 200)
        before = Post.objects.count()
        r = self.client.post(reverse("feed:post_create"), {"body": "hello"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Post.objects.count(), before)
        ajax = self.client.post(reverse("feed:like", args=[self.post.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(ajax.status_code, 403)

    def test_suspended_and_banned_are_sent_to_the_decision_page(self):
        self.ban_like(self.a, "suspend", 5)
        r = self.client.get(reverse("feed:home"))
        self.assertRedirects(r, reverse("moderation:restricted"), fetch_redirect_response=False)
        page = self.client.get(reverse("moderation:restricted"))
        self.assertContains(page, "Your account is suspended")
        self.assertContains(page, "Posting spam links")
        self.assertContains(page, "Send appeal")
        self.assertEqual(self.client.get(reverse("feed:post_detail", args=[self.post.pk])).status_code, 302)

    def test_permanent_ban_has_no_end_and_can_still_log_out(self):
        self.ban_like(self.a, "ban")
        self.a.refresh_from_db()
        self.assertEqual((self.a.restriction, self.a.restricted_until), ("ban", None))
        self.assertContains(self.client.get(reverse("moderation:restricted")), "permanently closed")
        self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)

    def test_suspension_ends_by_itself(self):
        s = self.ban_like(self.a, "suspend", 2)
        past = timezone.now() - timedelta(minutes=1)
        Sanction.objects.filter(pk=s.pk).update(ends=past)
        type(self.a).objects.filter(pk=self.a.pk).update(restricted_until=past)
        r = self.client.get(reverse("feed:home"))
        self.assertEqual(r.status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual(self.a.restriction, "")
        self.assertEqual(Sanction.objects.get(pk=s.pk).status, "expired")
        self.assertTrue(Notification.objects.filter(recipient=self.a, kind="mod_restored").exists())

    def test_strongest_decision_wins_and_lifting_restores_the_rest(self):
        s1 = self.ban_like(self.a, "limit", 10)
        s2 = self.ban_like(self.a, "suspend", 3)
        self.a.refresh_from_db()
        self.assertEqual(self.a.restriction, "suspend")
        svc.lift_sanction(s2, self.mod, "ok")
        self.a.refresh_from_db()
        self.assertEqual(self.a.restriction, "limit")
        svc.lift_sanction(s1, self.mod, "ok")
        self.a.refresh_from_db()
        self.assertEqual(self.a.restriction, "")

    def test_suspended_users_posts_and_profile_disappear(self):
        self.ban_like(self.b, "suspend", 3)
        self.assertNotContains(self.client.get(reverse("feed:home") + "?scope=all"), "Buy cheap followers")
        self.assertEqual(self.client.get(self.b.get_absolute_url()).status_code, 404)
        self.assertEqual(self.login(self.mod).get(self.b.get_absolute_url()).status_code, 200)  # staff can still look

    def test_decision_rules(self):
        with self.assertRaises(ValueError):
            svc.apply_sanction(self.mod2, "ban", "spam", "x", self.mod)       # staff are protected
        with self.assertRaises(ValueError):
            svc.apply_sanction(self.a, "suspend", "spam", "", self.mod, days=3)  # reason is required
        with self.assertRaises(ValueError):
            svc.apply_sanction(self.a, "suspend", "spam", "x", self.mod, days=0)
        with self.assertRaises(ValueError):
            svc.apply_sanction(self.a, "suspend", "spam", "x", self.mod, days=999)
        self.assertEqual(Sanction.objects.count(), 0)

    def test_strike_ladder_escalates(self):
        kinds = []
        for _i in range(5):
            kinds.append(svc.suggest_action(self.a, "spam")["kind"])
            self.ban_like(self.a, "warning")
        self.assertEqual(kinds, ["warning", "limit", "suspend", "suspend", "ban"])
        self.assertEqual(svc.suggest_action(self.c, "scam")["kind"], "limit")  # serious rule skips a step

    # ------------------------------------------------------------ appeals
    def appeal(self, user, s, msg="This was a mistake, I only shared my own portfolio link once.", evidence=None):
        data = {"message": msg}
        if evidence:
            data["evidence"] = evidence
        return self.login(user).post(reverse("moderation:appeal_create", args=[s.pk]), data)

    def test_banned_user_can_claim_and_appeal_rules(self):
        s = self.ban_like(self.a, "ban")
        self.appeal(self.a, s, msg="short")
        self.assertEqual(Appeal.objects.count(), 0)                      # too short
        self.appeal(self.a, s, evidence=png())
        ap = Appeal.objects.get()
        self.assertTrue(ap.evidence)
        self.assertTrue(Notification.objects.filter(recipient=self.mod, kind="mod_appeal_new").exists())
        self.appeal(self.a, s)
        self.assertEqual(Appeal.objects.count(), 1)                      # one pending at a time
        self.assertIsNotNone(svc.appeal_block_reason(s))

    def test_appeal_is_limited_and_has_a_cooldown(self):
        s = self.ban_like(self.a, "suspend", 30)
        self.appeal(self.a, s)
        ap = Appeal.objects.get()
        svc.decide_appeal(ap, self.mod2, False, "Evidence is not enough")
        self.assertIn("again after", str(svc.appeal_block_reason(Sanction.objects.get(pk=s.pk))))
        Appeal.objects.filter(pk=ap.pk).update(reviewed=timezone.now() - timedelta(hours=30))
        self.appeal(self.a, s)
        self.assertEqual(Appeal.objects.count(), 2)
        svc.decide_appeal(Appeal.objects.filter(status="pending").get(), self.mod2, False, "Final")
        Appeal.objects.update(reviewed=timezone.now() - timedelta(days=3))
        self.assertIn("all appeals", str(svc.appeal_block_reason(Sanction.objects.get(pk=s.pk))))

    def test_nobody_can_appeal_someone_elses_decision(self):
        s = self.ban_like(self.a, "suspend", 3)
        self.assertEqual(self.appeal(self.c, s).status_code, 404)
        self.assertEqual(Appeal.objects.count(), 0)

    def test_four_eyes_original_moderator_cannot_judge(self):
        s = self.ban_like(self.a, "suspend", 3, actor=self.mod)
        self.appeal(self.a, s)
        ap = Appeal.objects.get()
        with self.assertRaises(ValueError):
            svc.decide_appeal(ap, self.mod, True, "ok")
        self.assertContains(self.login(self.mod).get(ap.get_absolute_url()), "another moderator must judge")
        svc.decide_appeal(ap, self.mod2, True, "Looks fine")                # a second moderator can
        self.assertEqual(Appeal.objects.get().status, "accepted")

    def test_sole_moderator_may_judge_when_nobody_else_exists(self):
        self.mod2.delete()
        s = self.ban_like(self.a, "suspend", 3, actor=self.mod)
        self.appeal(self.a, s)
        svc.decide_appeal(Appeal.objects.get(), self.mod, False, "Stays")

    def test_accepting_an_appeal_restores_everything(self):
        for u in (self.a, self.c):
            svc.create_report(u, "post", self.post, "spam")
        rep = Report.objects.filter(reporter=self.a).get()
        svc.decide_report(rep, self.mod, "ban", "spam", "Spam", note="", remove_content=True)
        self.b.refresh_from_db()
        self.assertEqual(self.b.restriction, "ban")
        s = Sanction.objects.get()
        self.appeal(self.b, s)
        resp = self.login(self.mod2).post(reverse("moderation:appeal_decide", args=[Appeal.objects.get().pk]), {"action": "accept", "note": "Not spam, sorry"})
        self.assertEqual(resp.status_code, 302)
        self.b.refresh_from_db()
        self.post.refresh_from_db()
        self.assertEqual((self.b.restriction, self.post.mod_state), ("", ""))
        self.assertEqual(Sanction.objects.get().status, "lifted")
        self.assertEqual(set(Report.objects.values_list("status", flat=True)), {"overturned"})  # reporters lose credibility
        self.assertTrue(Notification.objects.filter(recipient=self.b, kind="mod_appeal_ok").exists())
        self.assertEqual(self.login(self.b).get(reverse("feed:home")).status_code, 200)         # can log in and use the site again

    def test_rejecting_needs_an_explanation(self):
        s = self.ban_like(self.a, "ban")
        self.appeal(self.a, s)
        ap = Appeal.objects.get()
        r = self.login(self.mod2).post(reverse("moderation:appeal_decide", args=[ap.pk]), {"action": "reject", "note": ""})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Appeal.objects.get().status, "pending")
        self.client.post(reverse("moderation:appeal_decide", args=[ap.pk]), {"action": "reject", "note": "Evidence shows a scam"})
        self.assertEqual(Appeal.objects.get().status, "rejected")
        self.login(self.a)
        self.assertContains(self.client.get(reverse("moderation:restricted")), "Evidence shows a scam")

    # ------------------------------------------------------------ access control
    def test_console_is_staff_only(self):
        for name in ("dashboard", "report_list", "user_list", "appeal_list", "log_list"):
            self.assertEqual(self.client.get(reverse(f"moderation:{name}")).status_code, 404)
        rep, _e = svc.create_report(self.a, "post", self.post, "spam")
        self.assertEqual(self.client.post(reverse("moderation:report_decide", args=[rep.pk]), {"action": "dismiss"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("moderation:user_sanction", args=[self.b.pk]), {"action": "ban"}).status_code, 404)
        self.assertFalse(Sanction.objects.exists())
        c = self.login(self.mod)
        for name in ("dashboard", "report_list", "user_list", "appeal_list", "log_list"):
            self.assertEqual(c.get(reverse(f"moderation:{name}")).status_code, 200)
        self.assertEqual(c.get(reverse("moderation:report_detail", args=[rep.pk])).status_code, 200)
        self.assertEqual(c.get(reverse("moderation:user_detail", args=[self.b.pk])).status_code, 200)

    def test_evidence_is_private(self):
        s = self.ban_like(self.a, "ban")
        self.appeal(self.a, s, evidence=png())
        ap = Appeal.objects.get()
        url = reverse("moderation:evidence", args=[ap.pk])
        self.assertEqual(self.login(self.a).get(url).status_code, 200)
        self.assertEqual(self.login(self.mod).get(url).status_code, 200)
        self.assertEqual(self.login(self.c).get(url).status_code, 404)

    def test_fake_evidence_file_is_rejected(self):
        s = self.ban_like(self.a, "ban")
        self.appeal(self.a, s, evidence=SimpleUploadedFile("x.png", b"not an image at all", "image/png"))
        self.assertEqual(Appeal.objects.count(), 0)

    def test_direct_sanction_from_member_page_and_lift(self):
        c = self.login(self.mod)
        c.post(reverse("moderation:user_sanction", args=[self.c.pk]), {"action": "limit", "days": "3", "rule": "harassment", "reason": "Rude messages"})
        self.c.refresh_from_db()
        self.assertEqual(self.c.restriction, "limit")
        s = Sanction.objects.get()
        c.post(reverse("moderation:sanction_lift", args=[s.pk]), {"reason": "Cooled down"})
        self.c.refresh_from_db()
        self.assertEqual(self.c.restriction, "")

    def test_comment_report_and_removal(self):
        cm = Comment.objects.create(post=self.post, author=self.c, body="scam link here")
        rep, err = svc.create_report(self.a, "comment", cm, "scam")
        self.assertIsNone(err)
        svc.decide_report(rep, self.mod, "remove", "scam", "Scam link")
        self.assertFalse(Comment.objects.filter(pk=cm.pk).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.c, kind="mod_content").exists())

    def test_blocked_commenter_is_hidden_on_post_detail(self):
        Comment.objects.create(post=self.post, author=self.c, body="visible comment text")
        Comment.objects.create(post=self.post, author=self.d, body="blocked commenter text")
        self.client.post(reverse("moderation:block", args=[self.d.pk]))
        page = self.client.get(reverse("feed:post_detail", args=[self.post.pk]))
        self.assertContains(page, "visible comment text")
        self.assertNotContains(page, "blocked commenter text")
