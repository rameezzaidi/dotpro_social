from .models import Appeal, Report, Sanction


def moderation(request):
    u = getattr(request, "user", None)
    if u is None or not u.is_authenticated:
        return {}
    ctx = {}
    if u.restriction == "limit":
        ctx["mod_limit"] = True
        ctx["mod_limit_until"] = u.restricted_until
    warning = Sanction.objects.filter(user=u, kind="warning", status="active", acknowledged=False).order_by("-id").first()
    if warning:
        ctx["mod_warning"] = warning
    if u.is_staff:
        ctx["mod_open_reports"] = Report.objects.filter(status="open").count()
        ctx["mod_pending_appeals"] = Appeal.objects.filter(status="pending").count()
    return ctx
