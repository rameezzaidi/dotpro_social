from django.conf import settings
from django.db import models
from django.utils import timezone


class Review(models.Model):
    """Client / employer / team feedback. Only possible after a real engagement (completed service, hire, launched project)."""

    KINDS = [("service", "Service"), ("job", "Job"), ("collab", "Project"), ("gig", "Gig")]
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_given")
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_received")
    kind = models.CharField(max_length=8, choices=KINDS)
    ref_id = models.PositiveIntegerField()           # ServiceRequest / Application / CollabProject id
    context = models.CharField(max_length=160, blank=True)
    rating = models.PositiveSmallIntegerField()      # 1..5
    text = models.TextField(max_length=1000, blank=True)
    hidden = models.BooleanField(default=False)      # hidden by moderators
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["reviewer", "subject", "kind", "ref_id"], name="uniq_review")]


class ExperienceConfirmation(models.Model):
    """A colleague confirms that a person worked at a company (employment) or contributed to a project."""

    KINDS = [("employment", "Employment"), ("project", "Project contribution")]
    STATUSES = [("pending", "Pending"), ("confirmed", "Confirmed"), ("declined", "Declined")]
    experience = models.ForeignKey("accounts.Experience", on_delete=models.CASCADE, related_name="confirmations")
    colleague = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="confirmations_asked")
    kind = models.CharField(max_length=10, choices=KINDS, default="employment")
    project_title = models.CharField(max_length=140, blank=True)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending", db_index=True)
    created = models.DateTimeField(default=timezone.now)
    decided = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["experience", "colleague", "kind", "project_title"], name="uniq_confirmation")]


class PassportSetting(models.Model):
    """Skill Passport: a shareable proof-of-work page. Private unless the owner turns the public link on."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="passport_setting")
    public = models.BooleanField(default=False)
    show_gigs = models.BooleanField(default=True)
    updated = models.DateTimeField(auto_now=True)
