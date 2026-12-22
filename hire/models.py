from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class Gig(models.Model):
    """A job a client wants done and is ready to pay for through escrow."""

    STATUSES = [("open", _("Open")), ("in_progress", _("In progress")), ("completed", _("Completed")), ("closed", _("Closed"))]
    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gigs")
    title = models.CharField(_("Title"), max_length=140)
    description = models.TextField(_("What needs to be done"), max_length=6000)
    skills = models.CharField(_("Skills needed (comma separated)"), max_length=200, blank=True)
    budget = models.DecimalField(_("Budget (PKR)"), max_digits=12, decimal_places=2)
    days = models.PositiveSmallIntegerField(_("Delivery time (days)"), default=7)
    status = models.CharField(max_length=12, choices=STATUSES, default="open", db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("hire:gig", args=[self.pk])

    def skill_list(self):
        return [s.strip() for s in self.skills.split(",") if s.strip()][:10]


class Proposal(models.Model):
    STATUSES = [("pending", _("Pending")), ("accepted", _("Accepted")), ("rejected", _("Declined")), ("withdrawn", _("Withdrawn"))]
    gig = models.ForeignKey(Gig, on_delete=models.CASCADE, related_name="proposals")
    freelancer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="proposals")
    cover = models.TextField(_("Why you are the right person"), max_length=3000)
    price = models.DecimalField(_("Your price (PKR)"), max_digits=12, decimal_places=2)
    days = models.PositiveSmallIntegerField(_("Delivery time (days)"), default=7)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending", db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created"]
        constraints = [models.UniqueConstraint(fields=["gig", "freelancer"], name="uniq_gig_proposal")]


class Contract(models.Model):
    STATUSES = [("active", _("Active")), ("completed", _("Completed")), ("cancelled", _("Cancelled"))]
    gig = models.OneToOneField(Gig, on_delete=models.CASCADE, related_name="contract")
    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contracts_as_client")
    freelancer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contracts_as_freelancer")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("8"))
    status = models.CharField(max_length=10, choices=STATUSES, default="active", db_index=True)
    created = models.DateTimeField(auto_now_add=True)
    completed = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]

    def get_absolute_url(self):
        return reverse("hire:contract", args=[self.pk])

    def other(self, user):
        return self.freelancer if user.id == self.client_id else self.client


class Milestone(models.Model):
    """One payable step. Money sits in escrow (taken from the client's wallet) from 'funded' until released or refunded."""

    STATUSES = [("pending", _("Not funded")), ("funded", _("In escrow")), ("submitted", _("Work submitted")),
                ("released", _("Paid")), ("refunded", _("Refunded")), ("disputed", _("In dispute"))]
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name="milestones")
    title = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    order = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending", db_index=True)
    note = models.CharField(max_length=1000, blank=True)       # delivery note / revision request / dispute reason
    submitted_at = models.DateTimeField(null=True, blank=True)
    disputed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    @property
    def holds_money(self):
        return self.status in ("funded", "submitted", "disputed")


class TalentProfile(models.Model):
    """Opt-in listing in Verified Talent. Contact details are only shown to members who unlock them."""

    AVAIL = [("any", _("Full-time or contract")), ("fulltime", _("Full-time")), ("contract", _("Contract / freelance"))]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="talent")
    listed = models.BooleanField(_("List me in Verified Talent"), default=False, db_index=True)
    availability = models.CharField(max_length=10, choices=AVAIL, default="any")
    note = models.CharField(_("Short note for employers"), max_length=200, blank=True)
    updated = models.DateTimeField(auto_now=True)


class TalentUnlock(models.Model):
    employer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="talent_unlocks")
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["employer", "candidate"], name="uniq_talent_unlock")]


class FreelanceProfile(models.Model):
    """'Active freelancer' status shown on the profile. Available freelancers get matching gigs and are suggested to clients."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="freelance")
    available = models.BooleanField(_("I am available for freelance projects"), default=True, db_index=True)
    headline = models.CharField(_("What you do (e.g. Django developer)"), max_length=100, blank=True)
    rate = models.PositiveIntegerField(_("Hourly rate (PKR, optional)"), null=True, blank=True)
    updated = models.DateTimeField(auto_now=True)
    last_alert = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return "%s (%s)" % (self.user, "available" if self.available else "busy")


class GigInvite(models.Model):
    gig = models.ForeignKey(Gig, on_delete=models.CASCADE, related_name="invites")
    freelancer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gig_invites")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["gig", "freelancer"], name="uniq_gig_invite")]


class ResultHire(models.Model):
    """Pay-per-Result Hiring: the employer pays ProNet's success fee only if the hire sticks.
    The fee is locked in escrow when the candidate joins and is paid to ProNet after `hold_days`; if the candidate leaves earlier it is refunded."""

    STATUSES = [("offered", _("Waiting for candidate")), ("declined", _("Declined")), ("held", _("In escrow")), ("released", _("Success fee paid")),
                ("left_reported", _("Left: waiting for confirmation")), ("refunded", _("Refunded")), ("disputed", _("In dispute"))]
    HOLDS = [(30, _("30 days")), (60, _("60 days")), (90, _("90 days"))]
    employer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="result_hires")
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="result_offers")
    job = models.ForeignKey("careers.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="result_hires")
    position = models.CharField(_("Position"), max_length=140)
    monthly_salary = models.PositiveIntegerField(_("Monthly salary (PKR)"))
    hold_days = models.PositiveSmallIntegerField(_("Success is counted after"), choices=HOLDS, default=30)
    fee = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=14, choices=STATUSES, default="offered", db_index=True)
    started = models.DateTimeField(null=True, blank=True)       # candidate joined and fee funded
    report_at = models.DateTimeField(null=True, blank=True)     # employer reported that the candidate left
    note = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def get_absolute_url(self):
        return reverse("hire:result", args=[self.pk])

    @property
    def due(self):
        from datetime import timedelta

        return self.started + timedelta(days=self.hold_days) if self.started else None
