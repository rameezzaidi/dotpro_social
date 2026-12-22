from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class MentorProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mentor")
    active = models.BooleanField(_("Accept session requests"), default=True, db_index=True)
    headline = models.CharField(_("What you mentor on (e.g. Django career guidance)"), max_length=120)
    topics = models.CharField(_("Topics / skills (comma separated)"), max_length=200)
    price = models.PositiveIntegerField(_("Price for a 30-minute session (PKR)"), default=1000)
    about = models.TextField(_("About you as a mentor"), max_length=1500, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    def topic_list(self):
        return [t.strip() for t in self.topics.split(",") if t.strip()][:8]

    def get_absolute_url(self):
        return reverse("mentor:detail", args=[self.user_id])

    def rating(self):
        from django.db.models import Avg, Count

        r = self.user.mentor_sessions.filter(status="completed", rating__isnull=False).aggregate(a=Avg("rating"), n=Count("id"))
        return (round(r["a"], 1) if r["a"] else None), r["n"]


class Booking(models.Model):
    """A paid 30-minute session. The fee sits in escrow from the request until the session is done."""

    STATUSES = [("requested", _("Waiting for mentor")), ("accepted", _("Confirmed")), ("completed", _("Completed")),
                ("declined", _("Declined")), ("cancelled", _("Cancelled")), ("disputed", _("In dispute")), ("refunded", _("Refunded"))]
    mentor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mentor_sessions")
    mentee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="booked_sessions")
    topic = models.CharField(_("What do you want help with?"), max_length=160)
    message = models.TextField(_("Details (optional)"), max_length=1000, blank=True)
    when = models.DateTimeField(_("Preferred time"))
    price = models.DecimalField(max_digits=10, decimal_places=2)
    fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("10"))
    meeting_link = models.CharField(_("Meeting link (Meet / Zoom / WhatsApp)"), max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="requested", db_index=True)
    note = models.CharField(max_length=500, blank=True)           # dispute reason
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    review = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def get_absolute_url(self):
        return reverse("mentor:booking", args=[self.pk])

    @property
    def holds_money(self):
        return self.status in ("requested", "accepted", "disputed")
