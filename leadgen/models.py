import secrets

from django.conf import settings
from django.db import models
from django.urls import reverse


def new_slug():
    return secrets.token_urlsafe(6).replace("_", "x").replace("-", "y").lower()


class LeadForm(models.Model):
    """A public form (link) that collects enquiries for a member's service, product or job."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lead_forms")
    title = models.CharField(max_length=100)
    slug = models.SlugField(max_length=16, unique=True, default=new_slug, editable=False)
    intro = models.TextField(max_length=600, blank=True, help_text="What you offer and what happens next")
    ask_phone = models.BooleanField(default=True)
    ask_company = models.BooleanField(default=False)
    ask_message = models.BooleanField(default=True)
    question = models.CharField(max_length=140, blank=True, help_text="Optional extra question, e.g. What is your budget?")
    thank_you = models.CharField(max_length=300, blank=True, default="Thank you. I will contact you shortly.")
    is_active = models.BooleanField(default=True)
    show_on_profile = models.BooleanField(default=False, help_text="Show a Get in touch button on my profile")
    views = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("leadgen:public", args=[self.slug])


class Lead(models.Model):
    NEW, CONTACTED, QUALIFIED, WON, LOST = "new", "contacted", "qualified", "won", "lost"
    STATUS = [(NEW, "New"), (CONTACTED, "Contacted"), (QUALIFIED, "Qualified"), (WON, "Won"), (LOST, "Lost")]

    form = models.ForeignKey(LeadForm, on_delete=models.CASCADE, related_name="leads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    company = models.CharField(max_length=100, blank=True)
    message = models.TextField(max_length=1500, blank=True)
    answer = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default=NEW, db_index=True)
    note = models.CharField(max_length=500, blank=True)
    source = models.CharField(max_length=20, blank=True)
    ip_hash = models.CharField(max_length=64, blank=True, db_index=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created"]
