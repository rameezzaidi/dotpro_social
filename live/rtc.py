"""JSON endpoints for our own WebRTC live rooms.

Browsers send audio/video straight to each other. These views only carry the small signalling messages (offer, answer,
ICE candidates), the room chat and who-is-in-the-room, using short polling because Vercel has no WebSockets.
"""
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from . import services
from .models import LiveMessage, LiveParticipant, LiveSession, LiveSignal

MAX_PAYLOAD = 24000
KINDS = {"sdp", "ice"}


def _err(msg, code=400):
    return JsonResponse({"ok": False, "error": msg}, status=code)


def _session(request, pk):
    s = get_object_or_404(LiveSession.objects.select_related("host", "group"), pk=pk)
    if not services.can_view(request.user, s):
        raise Http404
    return s


def _body(request):
    try:
        data = json.loads(request.body.decode() or "{}")
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def _me(s, user):
    return LiveParticipant.objects.filter(session=s, user=user, present=True, kicked=False).first()


def _person(p):
    return {"id": p.user_id, "name": p.user.full_name, "role": p.role, "hand": p.hand, "online": p.last_seen >= services.online_cutoff()}


def _roster(s):
    cutoff = services.online_cutoff()
    return LiveParticipant.objects.filter(session=s, present=True, kicked=False, last_seen__gte=cutoff).select_related("user")


@login_required
@require_POST
def join(request, pk):
    s = _session(request, pk)
    if s.status != "live":
        return _err(_("This live session is not running."), 409)
    with transaction.atomic():
        p = LiveParticipant.objects.select_for_update().filter(session=s, user=request.user).first()
        if p and p.kicked:
            return _err(_("The host removed you from this room."), 403)
        is_host = s.host_id == request.user.id
        if not (p and p.present and p.last_seen >= services.online_cutoff()) and not is_host:
            if _roster(s).count() >= settings.LIVE_MAX_PARTICIPANTS:
                return _err(_("This room is full (%(n)d people).") % {"n": settings.LIVE_MAX_PARTICIPANTS}, 409)
        if p is None:
            p = LiveParticipant(session=s, user=request.user)
        p.role = LiveParticipant.HOST if is_host else (p.role if p.role == LiveParticipant.SPEAKER and p.pk else LiveParticipant.VIEWER)
        p.present, p.hand, p.last_seen = True, False, timezone.now()
        p.save()
    last_sig = LiveSignal.objects.filter(session=s, recipient=request.user).order_by("-id").values_list("id", flat=True).first() or 0
    LiveSignal.objects.filter(session=s, recipient=request.user).delete()   # stale messages from an earlier visit
    last_msg = LiveMessage.objects.filter(session=s).order_by("-id").values_list("id", flat=True).first() or 0
    return JsonResponse({
        "ok": True, "me": {"id": request.user.id, "name": request.user.full_name, "role": p.role},
        "audio_only": s.is_audio, "ice": services.ice_servers(request.user),
        "max_speakers": settings.LIVE_MAX_SPEAKERS, "last_chat": max(0, last_msg - 30), "last_signal": 0,
    })


@login_required
@require_GET
def poll(request, pk):
    s = _session(request, pk)
    p = _me(s, request.user)
    if p is None:
        return _err(_("Join the room first."), 403)
    p.last_seen = timezone.now()
    p.save(update_fields=["last_seen"])
    try:
        since = int(request.GET.get("since", 0))
        since_chat = int(request.GET.get("chat", 0))
    except ValueError:
        since, since_chat = 0, 0
    LiveSignal.objects.filter(session=s, recipient=request.user, id__lte=since).delete()   # delivered earlier
    sigs = list(LiveSignal.objects.filter(session=s, recipient=request.user, id__gt=since).order_by("id")[:60])
    chat = list(LiveMessage.objects.filter(session=s, id__gt=since_chat).select_related("user").order_by("id")[:40])
    host_online = LiveParticipant.objects.filter(session=s, user_id=s.host_id, present=True, last_seen__gte=services.online_cutoff()).exists()
    return JsonResponse({
        "ok": True, "status": s.status, "host_online": host_online, "me": {"role": p.role, "hand": p.hand},
        "people": [_person(x) for x in _roster(s)],
        "signals": [{"id": x.id, "from": x.sender_id, "kind": x.kind, "payload": x.payload} for x in sigs],
        "chat": [{"id": m.id, "user": m.user_id, "name": m.user.full_name, "body": m.body} for m in chat],
    })


@login_required
@require_POST
def signal(request, pk):
    s = _session(request, pk)
    if s.status != "live" or _me(s, request.user) is None:
        return _err(_("Join the room first."), 403)
    data = _body(request)
    kind = data.get("kind")
    payload = data.get("payload")
    try:
        to = int(data.get("to"))
    except (TypeError, ValueError):
        return _err("to")
    if kind not in KINDS or not isinstance(payload, (dict, str)) or to == request.user.id:
        return _err("bad signal")
    text = payload if isinstance(payload, str) else json.dumps(payload)
    if len(text) > MAX_PAYLOAD:
        return _err("too big", 413)
    if not LiveParticipant.objects.filter(session=s, user_id=to, present=True, kicked=False).exists():
        return JsonResponse({"ok": True, "gone": True})
    LiveSignal.objects.create(session=s, sender=request.user, recipient_id=to, kind=kind, payload=text)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def chat(request, pk):
    s = _session(request, pk)
    if s.status != "live" or _me(s, request.user) is None:
        return _err(_("Join the room first."), 403)
    body = " ".join(str(_body(request).get("body", "")).split())[:300]
    if not body:
        return _err("empty")
    LiveMessage.objects.create(session=s, user=request.user, body=body)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def hand(request, pk):
    s = _session(request, pk)
    p = _me(s, request.user)
    if p is None or s.status != "live":
        return _err(_("Join the room first."), 403)
    if p.role == LiveParticipant.VIEWER:
        p.hand = not p.hand
        p.save(update_fields=["hand"])
    return JsonResponse({"ok": True, "hand": p.hand})


@login_required
@require_POST
def role(request, pk):
    """Host only: let a viewer speak, send a speaker back to the audience, or remove someone."""
    s = get_object_or_404(LiveSession, pk=pk, host=request.user)
    if s.status != "live":
        return _err(_("This live session is not running."), 409)
    data = _body(request)
    action = data.get("action")
    p = LiveParticipant.objects.filter(session=s, user_id=data.get("user") if str(data.get("user", "")).isdigit() else 0).exclude(user=request.user).first()
    if p is None or action not in ("speaker", "viewer", "kick"):
        return _err("bad request")
    if action == "speaker":
        speakers = LiveParticipant.objects.filter(session=s, present=True, kicked=False, role__in=["host", "speaker"]).count()
        if p.role != LiveParticipant.SPEAKER and speakers >= settings.LIVE_MAX_SPEAKERS:
            return _err(_("Only %(n)d people can speak at once.") % {"n": settings.LIVE_MAX_SPEAKERS}, 409)
        p.role, p.hand = LiveParticipant.SPEAKER, False
    elif action == "viewer":
        p.role, p.hand = LiveParticipant.VIEWER, False
    else:
        p.kicked, p.present, p.role = True, False, LiveParticipant.VIEWER
    p.save()
    return JsonResponse({"ok": True})


@login_required
@require_POST
def leave(request, pk):
    s = _session(request, pk)
    p = LiveParticipant.objects.filter(session=s, user=request.user).first()
    if p:
        p.present, p.hand = False, False
        if p.role == LiveParticipant.SPEAKER:
            p.role = LiveParticipant.VIEWER
        p.save(update_fields=["present", "hand", "role"])
    LiveSignal.objects.filter(session=s).filter(recipient=request.user).delete()
    return JsonResponse({"ok": True})
