from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from community.models import GroupMember
from moderation.services import blocked_pair_ids, is_blocked_between
from network.services import connected_ids
from notifications.services import notify

from .models import LiveSession

User = get_user_model()
NOTIFY_CAP = 300


def expire_stale():
    """No background jobs on Vercel, so old rooms are closed lazily when someone opens the Live pages."""
    now = timezone.now()
    LiveSession.objects.filter(status="live", started_at__lt=now - timedelta(hours=12)).update(status="ended", ended_at=now)
    LiveSession.objects.filter(status="scheduled", scheduled_at__lt=now - timedelta(hours=24)).update(status="ended", ended_at=now)


def visible(user):
    gids = list(GroupMember.objects.filter(user=user, status="active").values_list("group_id", flat=True))
    conn = connected_ids(user)
    q = (
        Q(host=user)
        | Q(group__isnull=True, audience="public")
        | Q(group__isnull=True, audience="connections", host_id__in=conn)
        | Q(group_id__in=gids)
    )
    qs = LiveSession.objects.filter(q).select_related("host", "group")
    blocked = blocked_pair_ids(user)
    return qs.exclude(host_id__in=blocked) if blocked else qs


def can_view(user, s):
    if s.host_id == user.id:
        return True
    if is_blocked_between(user, s.host):
        return False
    if s.group_id:
        return s.group.is_member(user)
    if s.audience == "connections":
        return s.host_id in connected_ids(user)
    return True


def audience_users(s):
    """The people who get a notification: group members, or the host's connections."""
    if s.group_id:
        ids = set(GroupMember.objects.filter(group_id=s.group_id, status="active").values_list("user_id", flat=True))
    else:
        ids = connected_ids(s.host)
    ids.discard(s.host_id)
    return list(User.objects.filter(id__in=ids, is_active=True)[:NOTIFY_CAP])


def announce(s, kind):
    users = audience_users(s)
    seen = {u.id for u in users}
    if kind == "live_started":  # people who asked for a reminder are told even if they are not in the audience list
        users += [r.user for r in s.rsvps.select_related("user") if r.user_id not in seen and r.user_id != s.host_id]
    for u in users:
        notify(u, s.host, kind, link=s.get_absolute_url(), note=s.title[:120])


def start(s):
    s.status, s.started_at = "live", timezone.now()
    s.save(update_fields=["status", "started_at"])
    announce(s, "live_started")


def end(s):
    s.status, s.ended_at = "ended", timezone.now()
    s.save(update_fields=["status", "ended_at"])
    s.signals.all().delete()
    s.participants.update(present=False, hand=False)


def cancel(s):
    s.status = "cancelled"
    s.save(update_fields=["status"])
    for r in s.rsvps.select_related("user"):
        notify(r.user, s.host, "live_cancelled", link=s.get_absolute_url(), note=s.title[:120])


# ---------------------------------------------------------------- own WebRTC rooms
import base64  # noqa: E402
import hashlib  # noqa: E402
import hmac  # noqa: E402
import time  # noqa: E402

from .models import LiveParticipant  # noqa: E402

ONLINE_SECS = 20


def ice_servers(user):
    """STUN, plus a TURN server with short-lived credentials (coturn 'use-auth-secret') when one is configured."""
    out = []
    if settings.LIVE_STUN_URLS:
        out.append({"urls": list(settings.LIVE_STUN_URLS)})
    if settings.LIVE_TURN_URLS and settings.LIVE_TURN_SECRET:
        name = "%d:%d" % (int(time.time()) + 6 * 3600, user.id)
        cred = base64.b64encode(hmac.new(settings.LIVE_TURN_SECRET.encode(), name.encode(), hashlib.sha1).digest()).decode()
        out.append({"urls": list(settings.LIVE_TURN_URLS), "username": name, "credential": cred})
    return out


def online_cutoff():
    return timezone.now() - timedelta(seconds=ONLINE_SECS)


def room_open(s):
    return s.status == "live"
