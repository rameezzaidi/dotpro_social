import secrets

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def new_room():
    return "pronet-" + secrets.token_hex(9)


class LiveSession(models.Model):
    """A live audio/video room. It can start right away or be scheduled; a group or an audience can join."""

    KINDS = [("video", _("Video")), ("audio", _("Audio only"))]
    AUDIENCES = [("public", _("Anyone on ProNet")), ("connections", _("My connections"))]
    STATUS = [("scheduled", _("Scheduled")), ("live", _("Live")), ("ended", _("Ended")), ("cancelled", _("Cancelled"))]

    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="live_sessions")
    group = models.ForeignKey("community.Group", null=True, blank=True, on_delete=models.CASCADE, related_name="live_sessions")
    title = models.CharField(_("Title"), max_length=120)
    description = models.TextField(_("What is this live about?"), max_length=1000, blank=True)
    kind = models.CharField(_("Type"), max_length=5, choices=KINDS, default="video")
    audience = models.CharField(_("Who can join"), max_length=12, choices=AUDIENCES, default="public")
    scheduled_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=10, choices=STATUS, default="scheduled", db_index=True)
    room = models.CharField(max_length=40, unique=True, default=new_room, editable=False)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["scheduled_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("live:detail", args=[self.pk])

    @property
    def is_audio(self):
        return self.kind == "audio"


class LiveRSVP(models.Model):
    session = models.ForeignKey(LiveSession, on_delete=models.CASCADE, related_name="rsvps")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="live_rsvps")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("session", "user")]


class LiveParticipant(models.Model):
    """Who is inside a live room right now (own WebRTC rooms, no third-party service)."""

    VIEWER, SPEAKER, HOST = "viewer", "speaker", "host"
    ROLES = [(VIEWER, _("Viewer")), (SPEAKER, _("Speaker")), (HOST, _("Host"))]

    session = models.ForeignKey(LiveSession, on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="live_participations")
    role = models.CharField(max_length=8, choices=ROLES, default=VIEWER)
    hand = models.BooleanField(default=False)
    kicked = models.BooleanField(default=False)
    present = models.BooleanField(default=True)
    last_seen = models.DateTimeField(default=timezone.now)
    joined = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("session", "user")]

    @property
    def can_publish(self):
        return self.role in (self.HOST, self.SPEAKER)


class LiveSignal(models.Model):
    """One WebRTC signalling message (offer / answer / ICE candidate) waiting for its recipient. Deleted once delivered."""

    session = models.ForeignKey(LiveSession, on_delete=models.CASCADE, related_name="signals")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=8)
    payload = models.TextField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["session", "recipient", "id"])]


class LiveMessage(models.Model):
    session = models.ForeignKey(LiveSession, on_delete=models.CASCADE, related_name="chat")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.CharField(max_length=300)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
