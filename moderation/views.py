from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from core.utils import safe_redirect
from feed.models import Comment, Post
from feed.services import can_view_post

from . import services as svc
from .models import REASONS, Appeal, ModLog, Report, Sanction, UserBlock

User = get_user_model()
DURATIONS = [1, 3, 7, 14, 30, 90, 180, 365]


def _staff(request):
    if not (request.user.is_authenticated and request.user.is_staff):
        raise Http404


# ================================================================== members
@login_required
def report(request, kind, pk):
    if kind == "user":
        obj = get_object_or_404(User, pk=pk, is_active=True)
    elif kind == "post":
        obj = get_object_or_404(Post.objects.select_related("author", "group"), pk=pk)
        if not can_view_post(request.user, obj):
            raise Http404
    elif kind == "comment":
        obj = get_object_or_404(Comment.objects.select_related("author", "post"), pk=pk)
    elif kind == "article":
        from articles.models import Article

        obj = get_object_or_404(Article.objects.select_related("author"), pk=pk, status="published")
    else:
        raise Http404
    if request.method == "POST":
        rep, err = svc.create_report(request.user, kind, obj, request.POST.get("reason", ""), request.POST.get("details", ""))
        if err:
            messages.error(request, err)
        else:
            messages.success(request, _("Thank you. Our team will review your report. You can follow it under My reports."))
            return redirect(request.POST.get("next") if (request.POST.get("next") or "").startswith("/") else "feed:home")
    return render(request, "moderation/report_form.html", {"kind": kind, "obj": obj, "reasons": REASONS, "next": request.GET.get("next", "")})


@login_required
def my_reports(request):
    items = Report.objects.filter(reporter=request.user).select_related("target_user")[:60]
    return render(request, "moderation/my_reports.html", {"items": items, "weight": svc.reporter_weight(request.user)})


@login_required
@require_POST
def block(request, user_id):
    other = get_object_or_404(User, pk=user_id, is_active=True)
    if other.id == request.user.id or other.is_staff:
        messages.error(request, _("You cannot block this account."))
        return redirect("feed:home")
    svc.block_user(request.user, other)
    messages.success(request, _("%(n)s is blocked. You will no longer see each other.") % {"n": other.full_name})
    nxt = request.POST.get("next") or ""
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "moderation:blocked")


@login_required
@require_POST
def unblock(request, user_id):
    other = get_object_or_404(User, pk=user_id)
    svc.unblock_user(request.user, other)
    messages.success(request, _("%(n)s is unblocked.") % {"n": other.full_name})
    return safe_redirect(request, "moderation:blocked")


@login_required
def blocked_list(request):
    rows = UserBlock.objects.filter(blocker=request.user).select_related("blocked")
    return render(request, "moderation/blocked.html", {"rows": rows})


@login_required
def restricted(request):
    """Account standing: the decision, its reason, the appeal form and the full record."""
    sanctions = list(request.user.sanctions.prefetch_related("appeals").all()[:30])
    current = [s for s in sanctions if s.restricts and s.is_live]
    current.sort(key=lambda s: svc.SEVERITY[s.kind], reverse=True)
    top = current[0] if current else None
    for s in sanctions:
        s.block_reason = svc.appeal_block_reason(s)
        s.appeal_list = list(s.appeals.all())
    return render(request, "moderation/restricted.html", {"top": top, "sanctions": sanctions, "state": request.user.restriction})


@login_required
@require_POST
def appeal_create(request, sanction_id):
    s = get_object_or_404(Sanction, pk=sanction_id, user=request.user)
    a, err = svc.create_appeal(request.user, s, request.POST.get("message", ""), request.FILES.get("evidence"))
    if err:
        messages.error(request, err)
    else:
        messages.success(request, _("Your appeal was sent. A different moderator will review it."))
    return redirect("moderation:restricted")


@login_required
@require_POST
def warning_ack(request, pk):
    Sanction.objects.filter(pk=pk, user=request.user, kind="warning").update(acknowledged=True)
    return safe_redirect(request, "feed:home")


@login_required
def evidence(request, pk):
    a = get_object_or_404(Appeal, pk=pk)
    if not (request.user.is_staff or a.user_id == request.user.id) or not a.evidence:
        raise Http404
    resp = FileResponse(a.evidence.open("rb"))
    resp["Cache-Control"] = "private, no-store"
    return resp


# ================================================================== moderators
def _tab_counts():
    return {
        "reports": Report.objects.filter(status="open").count(),
        "appeals": Appeal.objects.filter(status="pending").count(),
        "live": Sanction.objects.filter(status="active", kind__in=("limit", "suspend", "ban")).count(),
    }


@login_required
def dashboard(request):
    _staff(request)
    since = timezone.now() - timedelta(days=7)
    top = (
        Report.objects.filter(status="open").values("target_user_id", "target_user__first_name", "target_user__last_name")
        .annotate(n=Count("id")).order_by("-n")[:6]
    )
    ctx = {
        "counts": _tab_counts(),
        "week_reports": Report.objects.filter(created__gte=since).count(),
        "week_actions": Sanction.objects.filter(starts__gte=since).count(),
        "top": top,
        "recent": ModLog.objects.select_related("actor", "target")[:12],
        "tab": "dashboard",
    }
    return render(request, "moderation/dashboard.html", ctx)


@login_required
def report_list(request):
    _staff(request)
    tab = request.GET.get("tab", "open")
    if tab not in ("open", "upheld", "dismissed", "overturned"):
        tab = "open"
    qs = Report.objects.filter(status=tab).select_related("reporter", "target_user", "post", "comment")
    if request.GET.get("reason") in dict(REASONS):
        qs = qs.filter(reason=request.GET["reason"])
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    counts = {s: Report.objects.filter(status=s).count() for s in ("open", "upheld", "dismissed", "overturned")}
    return render(request, "moderation/report_list.html", {"page": page, "tab": "reports", "status": tab, "counts": counts, "reasons": REASONS, "tabcounts": _tab_counts()})


def _decision_ctx(target, rule):
    sugg = svc.suggest_action(target, rule)
    return {"reasons": REASONS, "durations": DURATIONS, "sugg": sugg, "kinds": Sanction.KINDS}


@login_required
def report_detail(request, pk):
    _staff(request)
    r = get_object_or_404(Report.objects.select_related("reporter", "target_user", "post", "comment", "handled_by", "sanction"), pk=pk)
    same = list(Report.objects.filter(target_key=r.target_key).select_related("reporter").order_by("-created"))
    open_weight = sum(x.weight for x in same if x.status == "open")
    target = r.target_user
    ctx = {
        "r": r, "same": same, "open_weight": round(open_weight, 2), "target": target, "tab": "reports",
        "history": target.sanctions.all()[:10],
        "other_reports": Report.objects.filter(target_user=target).exclude(target_key=r.target_key).count(),
        "tabcounts": _tab_counts(),
        "protected": target.is_staff,
        **_decision_ctx(target, r.reason),
    }
    return render(request, "moderation/report_detail.html", ctx)


@login_required
@require_POST
def report_decide(request, pk):
    _staff(request)
    r = get_object_or_404(Report.objects.select_related("target_user", "post", "comment"), pk=pk)
    p = request.POST
    try:
        svc.decide_report(
            r, request.user, p.get("action", ""), p.get("rule", "other"), p.get("reason", ""),
            days=p.get("days"), note=p.get("note", ""), remove_content=bool(p.get("remove_content")),
        )
    except ValueError as e:
        messages.error(request, str(e))
        return redirect(r)
    messages.success(request, _("Decision saved. Everyone who reported this was notified."))
    return redirect("moderation:report_list")


@login_required
def user_list(request):
    _staff(request)
    q = (request.GET.get("q") or "").strip()
    state = request.GET.get("state", "")
    qs = User.objects.filter(is_active=True, is_staff=False)
    for term in q.split()[:4]:
        qs = qs.filter(Q(first_name__icontains=term) | Q(last_name__icontains=term) | Q(email__icontains=term))
    if state == "restricted":
        qs = qs.exclude(restriction="")
    qs = qs.annotate(rep_n=Count("reports_received", distinct=True)).order_by("-rep_n", "first_name")
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "moderation/user_list.html", {"page": page, "q": q, "state": state, "tab": "users", "tabcounts": _tab_counts()})


@login_required
def user_detail(request, pk):
    _staff(request)
    u = get_object_or_404(User, pk=pk)
    ctx = {
        "u": u, "tab": "users", "tabcounts": _tab_counts(),
        "sanctions": u.sanctions.select_related("issued_by").prefetch_related("appeals").all()[:30],
        "reports": Report.objects.filter(target_user=u).select_related("reporter")[:20],
        "blocked_by": UserBlock.objects.filter(blocked=u).count(),
        "protected": u.is_staff,
        **_decision_ctx(u, "other"),
    }
    return render(request, "moderation/user_detail.html", ctx)


@login_required
@require_POST
def user_sanction(request, pk):
    _staff(request)
    u = get_object_or_404(User, pk=pk)
    p = request.POST
    try:
        svc.apply_sanction(u, p.get("action", ""), p.get("rule", "other"), p.get("reason", ""), request.user, days=p.get("days"), note=p.get("note", ""))
        messages.success(request, _("Decision saved and the user was notified."))
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("moderation:user_detail", pk=u.pk)


@login_required
@require_POST
def sanction_lift(request, pk):
    _staff(request)
    s = get_object_or_404(Sanction.objects.select_related("user"), pk=pk)
    svc.lift_sanction(s, request.user, (request.POST.get("reason") or "Lifted by moderator").strip())
    messages.success(request, _("The decision was lifted."))
    return redirect("moderation:user_detail", pk=s.user_id)


@login_required
def appeal_list(request):
    _staff(request)
    tab = request.GET.get("tab", "pending")
    if tab not in ("pending", "accepted", "rejected"):
        tab = "pending"
    qs = Appeal.objects.filter(status=tab).select_related("user", "sanction")
    counts = {s: Appeal.objects.filter(status=s).count() for s in ("pending", "accepted", "rejected")}
    return render(request, "moderation/appeal_list.html", {"items": qs[:100], "status": tab, "counts": counts, "tab": "appeals", "tabcounts": _tab_counts()})


@login_required
def appeal_detail(request, pk):
    _staff(request)
    a = get_object_or_404(Appeal.objects.select_related("user", "sanction__issued_by", "reviewer"), pk=pk)
    ctx = {
        "a": a, "s": a.sanction, "tab": "appeals", "tabcounts": _tab_counts(),
        "can_decide": svc.can_decide_appeal(request.user, a),
        "reports": a.sanction.reports.select_related("reporter")[:10],
        "history": a.user.sanctions.exclude(pk=a.sanction_id)[:8],
    }
    return render(request, "moderation/appeal_detail.html", ctx)


@login_required
@require_POST
def appeal_decide(request, pk):
    _staff(request)
    a = get_object_or_404(Appeal.objects.select_related("sanction", "user"), pk=pk)
    try:
        svc.decide_appeal(a, request.user, request.POST.get("action") == "accept", request.POST.get("note", ""))
    except ValueError as e:
        messages.error(request, str(e))
        return redirect(a)
    messages.success(request, _("Appeal decided and the user was notified."))
    return redirect("moderation:appeal_list")


@login_required
def log_list(request):
    _staff(request)
    page = Paginator(ModLog.objects.select_related("actor", "target"), 40).get_page(request.GET.get("page"))
    return render(request, "moderation/log_list.html", {"page": page, "tab": "log", "tabcounts": _tab_counts()})
