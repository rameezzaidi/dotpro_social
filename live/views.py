import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from community.models import Group

from . import services
from .forms import LiveForm
from .models import LiveRSVP, LiveSession


def _get(request, pk):
    s = get_object_or_404(LiveSession.objects.select_related("host", "group"), pk=pk)
    if not services.can_view(request.user, s):
        raise Http404
    return s


@login_required
def live_home(request):
    services.expire_stale()
    qs = services.visible(request.user)
    now = timezone.now()
    ctx = {
        "live_now": qs.filter(status="live").order_by("-started_at"),
        "upcoming": qs.filter(status="scheduled").order_by("scheduled_at")[:30],
        "past": qs.filter(status="ended").order_by("-ended_at")[:8],
        "mine": LiveSession.objects.filter(host=request.user).exclude(status__in=["live", "ended", "cancelled"]).order_by("scheduled_at"),
        "now": now,
    }
    return render(request, "live/home.html", ctx)


@login_required
def live_new(request):
    initial = {}
    slug = request.GET.get("group")
    if slug:
        g = Group.objects.filter(slug=slug, members__user=request.user, members__status="active", members__role="admin").first()
        if g:
            initial["group"] = g
    form = LiveForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        s = form.save(commit=False)
        s.host = request.user
        s.audience = form.cleaned_data["audience"]
        when = form.cleaned_data.get("scheduled_at")
        s.scheduled_at = when or timezone.now()
        s.save()
        if when:
            services.announce(s, "live_scheduled")
            messages.success(request, _("Your live session is scheduled."))
            return redirect(s)
        services.start(s)
        messages.success(request, _("You are live. Share the link or wait for people to join."))
        return redirect(s)
    return render(request, "live/new.html", {"form": form})


@login_required
def live_detail(request, pk):
    services.expire_stale()
    s = _get(request, pk)
    is_host = s.host_id == request.user.id
    ctx = {
        "s": s, "is_host": is_host,
        "rsvped": s.rsvps.filter(user=request.user).exists(),
        "rsvp_count": s.rsvps.count(),
    }
    if s.status == "live":
        ctx["rtc_text"] = json.dumps({
            "error": _("Something went wrong."), "noMedia": _("This browser cannot use the camera. Try Chrome, Edge, Firefox or Safari over https."),
            "denied": _("Camera or microphone is blocked. Allow it in the browser address bar and join again."), "host": _("Host"), "you": _("you"),
            "speaker": _("Speaker"), "allow": _("Let speak"), "mute": _("Back to audience"), "remove": _("Remove"),
            "mic": _("Mic on"), "micOff": _("Mic off"), "cam": _("Camera on"), "camOff": _("Camera off"), "share": _("Share screen"),
            "stopShare": _("Stop sharing"), "hand": _("✋ Ask to speak"), "leave": _("Leave"), "ended": _("The host ended this live session."),
            "hostAway": _("The host is not connected right now. Please wait…"),
        })
    return render(request, "live/detail.html", ctx)


def _host_only(request, pk):
    s = get_object_or_404(LiveSession, pk=pk, host=request.user)
    return s


@login_required
@require_POST
def live_start(request, pk):
    s = _host_only(request, pk)
    if s.status == "scheduled":
        services.start(s)
    return redirect(s)


@login_required
@require_POST
def live_end(request, pk):
    s = _host_only(request, pk)
    if s.status == "live":
        services.end(s)
        messages.success(request, _("The live session has ended."))
    return redirect(s)


@login_required
@require_POST
def live_cancel(request, pk):
    s = _host_only(request, pk)
    if s.status == "scheduled":
        services.cancel(s)
        messages.info(request, _("The live session was cancelled."))
    return redirect(s)


@login_required
@require_POST
def live_rsvp(request, pk):
    s = _get(request, pk)
    if s.status == "scheduled":
        obj, created = LiveRSVP.objects.get_or_create(session=s, user=request.user)
        if not created:
            obj.delete()
    return redirect(s)
