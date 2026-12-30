import csv
import hashlib
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import Lead

MAX_FORMS = 10
PER_FORM_PER_HOUR = 5
PER_IP_PER_HOUR = 15


def ip_of(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR", "")
    return hashlib.sha256(f"{settings.SECRET_KEY}|{ip}".encode()).hexdigest()


def rate_limited(form, ip_hash):
    since = timezone.now() - timedelta(hours=1)
    recent = Lead.objects.filter(ip_hash=ip_hash, created__gte=since)
    return recent.count() >= PER_IP_PER_HOUR or recent.filter(form=form).count() >= PER_FORM_PER_HOUR


def is_duplicate(form, email):
    return Lead.objects.filter(form=form, email__iexact=email, created__gte=timezone.now() - timedelta(hours=24)).exists()


def safe_cell(v):
    """Stops spreadsheet formula injection in exports."""
    v = "" if v is None else str(v).replace("\r", " ").replace("\n", " ")
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t") else v


def write_csv(response, leads, form):
    w = csv.writer(response)
    w.writerow(["Date", "Name", "Email", "Phone", "Company", "Message", form.question or "Answer", "Status", "Note"])
    for l in leads:
        w.writerow([l.created.strftime("%Y-%m-%d %H:%M"), *map(safe_cell, (l.name, l.email, l.phone, l.company, l.message, l.answer, l.get_status_display(), l.note))])
    return response
