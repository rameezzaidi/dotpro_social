from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class Notification(models.Model):
    KINDS = [
        ("connection_request", _("sent you a connection request")),
        ("connection_accepted", _("accepted your connection request")),
        ("birthday_wish", _("wished you a happy birthday")),
        ("lead_new", _("sent you a new lead")),
        ("ad_done", _("Your ad campaign has finished")),
        ("interview_new", _("invited you to an interview")),
        ("interview_reply", _("replied to an interview")),
        ("like", _("liked your post")),
        ("comment", _("commented on your post")),
        ("share", _("shared your post")),
        ("job_application", _("applied to your job")),
        ("application_status", _("updated your application status")),
        ("service_request", _("sent you a service request")),
        ("service_reply", _("replied to your service request")),
        ("endorsement", _("endorsed one of your skills")),
        ("collab_request", _("wants to join your project")),
        ("collab_reply", _("replied to your join request")),
        ("purchase", _("bought your product")),
        ("tip", _("sent you a tip")),
        ("wallet_credited", _("credited your wallet")),
        ("payment_rejected", _("could not verify your payment proof")),
        ("payment_review", _("sent a payment proof to review")),
        ("challenge_review", _("reviewed your challenge submission")),
        ("profile_view", _("viewed your profile")),
        ("verification_submitted", _("submitted an identity verification for review")),
        ("verification_approved", _("verified your identity. The badge is now on your profile.")),
        ("verification_rejected", _("could not approve your identity verification")),
        ("page_message", _("sent a message to your page")),
        ("page_reply", _("replied to your message")),
        ("page_follow", _("started following your page")),
        ("group_request", _("asked to join your group")),
        ("group_approved", _("approved your request to join the group")),
        ("group_post", _("posted in your group")),
        ("mod_warning", _("issued a warning on your account")),
        ("mod_limit", _("put your account in read-only mode")),
        ("mod_suspend", _("suspended your account")),
        ("mod_ban", _("permanently closed your account")),
        ("mod_restored", _("restored your account")),
        ("mod_content", _("removed one of your posts or comments")),
        ("mod_appeal_ok", _("accepted your appeal")),
        ("mod_appeal_no", _("reviewed your appeal and kept the decision")),
        ("mod_report_done", _("reviewed your report. Thank you for helping keep ProNet safe")),
        ("mod_appeal_new", _("filed an appeal against a moderation decision")),
        ("mod_hidden", _("hid your post while it is being reviewed")),
        ("mod_autohide", _("A post was hidden automatically after several reports")),
        ("verify_request", _("asked you to confirm that you worked together")),
        ("verify_done", _("confirmed your work experience")),
        ("review_new", _("left you feedback")),
        ("colleague_joined", _("joined your company")),
        ("mention", _("mentioned you in a post")),
        ("page_mention", _("mentioned your page in a post")),
        ("gig_proposal", _("sent a proposal for your gig")),
        ("gig_accepted", _("accepted your proposal")),
        ("gig_funded", _("funded a milestone in escrow")),
        ("gig_submitted", _("submitted work for your review")),
        ("gig_revision", _("asked for a revision")),
        ("gig_released", _("released your payment")),
        ("gig_refunded", _("refunded the escrow payment")),
        ("gig_disputed", _("opened a dispute on a milestone")),
        ("talent_unlock", _("unlocked your contact details in Verified Talent")),
        ("gig_match", _("posted a gig that matches your skills")),
        ("freelancer_match", _("is available for freelance work that matches your gig")),
        ("gig_invite", _("invited you to send a proposal")),
        ("mentor_request", _("requested a mentor session with you")),
        ("mentor_accepted", _("confirmed your mentor session")),
        ("mentor_declined", _("declined the session and you were refunded")),
        ("mentor_cancelled", _("cancelled the mentor session")),
        ("mentor_paid", _("completed a session with you. Payment released")),
        ("mentor_disputed", _("opened a dispute on a mentor session")),
        ("result_offer", _("sent you a Pay-per-Result hiring offer")),
        ("result_started", _("confirmed they joined. The success fee is in escrow")),
        ("result_declined", _("declined the hiring offer")),
        ("result_left", _("reported that you left the job")),
        ("result_disputed", _("disputed the report that they left")),
        ("result_released", _("The hire stayed. Success fee paid")),
        ("result_refunded", _("The success fee was refunded")),
        ("article_comment", _("commented on your article")),
        ("live_scheduled", _("scheduled a live session")),
        ("live_started", _("is live now")),
        ("live_cancelled", _("cancelled a live session")),
        ("job_alert", _("posted a job that matches your alert")),
        ("colleague_past", _("also added your company to their experience")),
        ("cv_viewed", _("viewed your CV")),
        ("cv_shortlisted", _("shortlisted you as a candidate")),
    ]

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=30, choices=KINDS)
    post = models.ForeignKey("feed.Post", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    link = models.CharField(max_length=200, blank=True)
    note = models.CharField(max_length=140, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"{self.actor} {self.kind} -> {self.recipient}"

    @property
    def text(self):
        base = dict(self.KINDS).get(self.kind, self.kind)
        return f"{base} ({self.note})" if self.note else base

    @property
    def url(self):
        if self.link:
            return self.link
        if self.kind in ("like", "comment", "share", "mention", "page_mention") and self.post_id:
            return reverse("feed:post_detail", args=[self.post_id])
        if self.kind == "connection_request":
            return reverse("network:index")
        return self.actor.get_absolute_url()
