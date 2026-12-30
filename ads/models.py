from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class AdCampaign(models.Model):
    """A paid promotion (Facebook Ads Manager style). The budget is taken from the wallet up front; unspent money is refunded."""

    POST, PAGE, LEADS, PROFILE = "post", "page", "leads", "profile"
    OBJECTIVES = [
        (POST, "Boost a post (more reach and engagement)"),
        (PAGE, "Grow my Page (more followers)"),
        (LEADS, "Get leads (lead form)"),
        (PROFILE, "Promote my profile (more visits)"),
    ]
    ACTIVE, PAUSED, COMPLETED, STOPPED = "active", "paused", "completed", "stopped"
    STATUS = [(ACTIVE, "Active"), (PAUSED, "Paused"), (COMPLETED, "Completed"), (STOPPED, "Stopped")]
    CTAS = [("learn", "Learn more"), ("signup", "Sign up"), ("contact", "Contact us"), ("follow", "Follow"), ("apply", "Apply now"), ("visit", "View profile")]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ad_campaigns")
    name = models.CharField(max_length=100)
    objective = models.CharField(max_length=8, choices=OBJECTIVES)
    post = models.ForeignKey("feed.Post", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    company = models.ForeignKey("careers.Company", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    lead_form = models.ForeignKey("leadgen.LeadForm", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    headline = models.CharField(max_length=90, blank=True)
    cta = models.CharField(max_length=8, choices=CTAS, default="learn")
    countries = models.CharField(max_length=300, blank=True, help_text=",PK,AE,")
    skills = models.CharField(max_length=300, blank=True)
    network_only = models.BooleanField(default=False)
    budget = models.DecimalField(max_digits=12, decimal_places=2)
    daily_budget = models.DecimalField(max_digits=12, decimal_places=2)
    spent = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("0"))
    refunded = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    cpm = models.DecimalField(max_digits=10, decimal_places=2)
    starts = models.DateTimeField(default=timezone.now, db_index=True)
    ends = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=10, choices=STATUS, default=ACTIVE, db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("ads:detail", args=[self.pk])

    @property
    def country_list(self):
        return [c for c in self.countries.split(",") if c]

    @property
    def skill_list(self):
        return [s.strip() for s in self.skills.split(",") if s.strip()]

    @property
    def remaining(self):
        return max(self.budget - self.spent, Decimal("0"))

    @property
    def percent_spent(self):
        return min(100, int(100 * self.spent / self.budget)) if self.budget else 0

    @property
    def is_live(self):
        return self.status == self.ACTIVE and self.starts <= timezone.now() < self.ends

    @property
    def target_label(self):
        if self.objective == self.POST and self.post_id:
            from core.richtext import to_text

            return (to_text(self.post.body) or "Post")[:60]
        if self.objective == self.PAGE and self.company_id:
            return self.company.name
        if self.objective == self.LEADS and self.lead_form_id:
            return self.lead_form.title
        return "Profile"


class AdDay(models.Model):
    """Daily numbers of one campaign: the source of the dashboard charts and of the daily-budget cap."""

    campaign = models.ForeignKey(AdCampaign, on_delete=models.CASCADE, related_name="days")
    day = models.DateField(db_index=True)
    impressions = models.PositiveIntegerField(default=0)
    clicks = models.PositiveIntegerField(default=0)
    results = models.PositiveIntegerField(default=0)       # leads / new followers
    spent = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal("0"))

    class Meta:
        ordering = ["day"]
        constraints = [models.UniqueConstraint(fields=["campaign", "day"], name="uniq_ad_day")]


class AdSeen(models.Model):
    """Who saw an ad: unique reach, the 3-a-day frequency cap and the member's 'Hide ad'."""

    campaign = models.ForeignKey(AdCampaign, on_delete=models.CASCADE, related_name="seen")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    count = models.PositiveIntegerField(default=0)
    day = models.DateField(default=timezone.localdate)
    day_count = models.PositiveSmallIntegerField(default=0)
    hidden = models.BooleanField(default=False)
    clicked = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign", "user"], name="uniq_ad_seen")]
