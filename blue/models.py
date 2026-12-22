from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

TRADES = [
    ("driver", _("Driver")), ("electrician", _("Electrician")), ("plumber", _("Plumber")), ("cook", _("Cook / Chef")),
    ("guard", _("Security guard")), ("mason", _("Mason")), ("carpenter", _("Carpenter")), ("painter", _("Painter")),
    ("welder", _("Welder")), ("ac_tech", _("AC technician")), ("mechanic", _("Mechanic")), ("tailor", _("Tailor")),
    ("rider", _("Delivery rider")), ("helper", _("Helper / Labour")), ("cleaner", _("Cleaner / Maid")),
    ("office_boy", _("Office boy")), ("salesman", _("Salesman / Shop staff")), ("other", _("Other")),
]
TRADE_LABEL = {k: v for k, v in TRADES}


class BlueProfile(models.Model):
    """A skilled-worker profile with just a phone number. Created on the web or by sending a WhatsApp message."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="blue_profile")
    name = models.CharField(_("Your name"), max_length=80)
    phone = models.CharField(_("WhatsApp number (e.g. 03001234567)"), max_length=20, unique=True)
    trade = models.CharField(_("Your work"), max_length=12, choices=TRADES, default="other", db_index=True)
    city = models.CharField(_("City"), max_length=60, db_index=True)
    years = models.PositiveSmallIntegerField(_("Years of experience"), default=0)
    expected_salary = models.PositiveIntegerField(_("Expected monthly pay (PKR)"), null=True, blank=True)
    about = models.CharField(_("Anything else employers should know"), max_length=240, blank=True)
    available = models.BooleanField(_("I am looking for work"), default=True, db_index=True)
    source = models.CharField(max_length=10, default="web")      # web | whatsapp
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated"]


class BlueJob(models.Model):
    poster = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blue_jobs")
    title = models.CharField(_("Job title"), max_length=100)
    trade = models.CharField(_("Work type"), max_length=12, choices=TRADES, default="other", db_index=True)
    city = models.CharField(_("City"), max_length=60, db_index=True)
    salary_min = models.PositiveIntegerField(_("Monthly pay from (PKR)"), null=True, blank=True)
    salary_max = models.PositiveIntegerField(_("Monthly pay to (PKR)"), null=True, blank=True)
    phone = models.CharField(_("WhatsApp number for applicants"), max_length=20)
    details = models.CharField(_("Details (timing, place, what is needed)"), max_length=400, blank=True)
    is_open = models.BooleanField(default=True, db_index=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created"]

    def get_absolute_url(self):
        return reverse("blue:job", args=[self.pk])
