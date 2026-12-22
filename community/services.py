from datetime import timedelta

from django.utils import timezone

from .models import PageVisit

VISIT_WINDOW = timedelta(minutes=30)


def log_page_visit(company, viewer):
    """Page visit log (admins ke visit nahi ginte; 30 min me ek hi)."""
    if company.can_manage(viewer):
        return
    since = timezone.now() - VISIT_WINDOW
    if not PageVisit.objects.filter(company=company, viewer=viewer, created__gte=since).exists():
        PageVisit.objects.create(company=company, viewer=viewer)
