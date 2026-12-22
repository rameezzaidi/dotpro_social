from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from verification.models import private_storage

# The rule that was broken. Shown to the user exactly like this, so nobody is punished for "unknown reasons".
REASONS = [
    ("spam", _("Spam or misleading promotion")),
    ("fake", _("Fake profile or impersonation")),
    ("harassment", _("Harassment or bullying")),
    ("hate", _("Hate speech or discrimination")),
    ("scam", _("Scam, fraud or fake job/offer")),
    ("explicit", _("Nudity or sexual content")),
    ("violence", _("Violence or threats")),
    ("privacy", _("Shares private information")),
    ("other", _("Something else")),
]
SEVERE = {"scam", "violence", "hate", "explicit"}  # these jump one step on the strike ladder


class UserBlock(models.Model):
    blocker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_made")
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_received")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["blocker", "blocked"], name="uniq_user_block")]
        ordering = ["-created"]


class Sanction(models.Model):
    WARNING, LIMIT, SUSPEND, BAN = "warning", "limit", "suspend", "ban"
    KINDS = [
        (WARNING, _("Warning")),
        (LIMIT, _("Read-only mode")),
        (SUSPEND, _("Temporary suspension")),
        (BAN, _("Permanent ban")),
    ]
    STATUS = [("active", _("Active")), ("expired", _("Expired")), ("lifted", _("Lifted"))]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sanctions")
    kind = models.CharField(max_length=8, choices=KINDS)
    rule = models.CharField(max_length=12, choices=REASONS, default="other")
    reason = models.TextField(max_length=600)                      # shown to the user
    internal_note = models.TextField(max_length=600, blank=True)   # staff only
    starts = models.DateTimeField(auto_now_add=True)
    ends = models.DateTimeField(null=True, blank=True)             # None = permanent (or a warning)
    status = models.CharField(max_length=8, choices=STATUS, default="active", db_index=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    acknowledged = models.BooleanField(default=False)              # warnings: the user pressed "I understand"
    lifted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    lifted_at = models.DateTimeField(null=True, blank=True)
    lift_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-starts", "-id"]
        indexes = [models.Index(fields=["user", "status"])]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.user}"

    @property
    def restricts(self):
        return self.kind != self.WARNING

    @property
    def is_live(self):
        from django.utils import timezone

        return self.status == "active" and (self.ends is None or self.ends > timezone.now())

    @property
    def can_appeal(self):
        from .services import appeal_block_reason

        return appeal_block_reason(self) is None


class Report(models.Model):
    STATUS = [("open", _("Under review")), ("upheld", _("Action taken")), ("dismissed", _("No violation found")), ("overturned", _("Overturned on appeal"))]

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    target_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_received")
    post = models.ForeignKey("feed.Post", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports")
    comment = models.ForeignKey("feed.Comment", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports")
    target_key = models.CharField(max_length=24)                   # "user:5" / "post:12" / "comment:9"
    snapshot = models.CharField(max_length=300, blank=True)        # what the content said when it was reported
    reason = models.CharField(max_length=12, choices=REASONS)
    details = models.TextField(max_length=500, blank=True)
    weight = models.FloatField(default=1.0)                        # reporter credibility at the time of reporting
    status = models.CharField(max_length=10, choices=STATUS, default="open", db_index=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    handled_at = models.DateTimeField(null=True, blank=True)
    resolution = models.CharField(max_length=300, blank=True)
    sanction = models.ForeignKey(Sanction, null=True, blank=True, on_delete=models.SET_NULL, related_name="reports")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["reporter", "target_key"], condition=Q(status="open"), name="uniq_open_report"),
        ]

    @property
    def kind(self):
        return self.target_key.split(":")[0]

    def get_absolute_url(self):
        return reverse("moderation:report_detail", args=[self.pk])


def evidence_path(instance, filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"appeals/{instance.user_id}/{instance.sanction_id}_{instance.pk or 'new'}.{ext[:5]}"


class Appeal(models.Model):
    STATUS = [("pending", _("Waiting for a second moderator")), ("accepted", _("Accepted")), ("rejected", _("Decision kept"))]

    sanction = models.ForeignKey(Sanction, on_delete=models.CASCADE, related_name="appeals")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="appeals")
    message = models.TextField(max_length=1500)
    evidence = models.FileField(storage=private_storage, upload_to=evidence_path, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="pending", db_index=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewer_note = models.CharField(max_length=500, blank=True)   # shown to the user
    reviewed = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["sanction"], condition=Q(status="pending"), name="one_pending_appeal"),
        ]

    def get_absolute_url(self):
        return reverse("moderation:appeal_detail", args=[self.pk])


class ModLog(models.Model):
    """Append-only audit trail of every moderation action (who, what, to whom, why)."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=30)
    summary = models.CharField(max_length=300)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
