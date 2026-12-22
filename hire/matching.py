"""Skill matching between open gigs (clients / 'finders') and available freelancers. Only skills the member typed are compared."""
from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import Skill
from moderation.models import UserBlock
from notifications.services import notify

from .models import FreelanceProfile, Gig, GigInvite


def _norm(s):
    return " ".join((s or "").lower().split())


def gig_terms(gig):
    return {_norm(x) for x in gig.skills.split(",") if _norm(x)}


def user_terms(user):
    return {_norm(n) for n in Skill.objects.filter(user=user).values_list("name", flat=True)}


def _blocked_ids(user):
    b = UserBlock.objects.filter(Q(blocker=user) | Q(blocked=user))
    return (set(b.values_list("blocker_id", flat=True)) | set(b.values_list("blocked_id", flat=True))) - {user.id}


def score(wanted, have):
    """-> (percent, matched skills). `wanted` = skills the gig asks for, `have` = the freelancer's skills."""
    if not wanted:
        return 0, []
    hit = sorted(wanted & have)
    return int(round(100 * len(hit) / len(wanted))), hit


def matching_gigs(user, limit=12):
    """Open gigs that fit this freelancer, best match first. -> list of (gig, percent, matched)"""
    have = user_terms(user)
    if not have:
        return []
    out = []
    qs = Gig.objects.filter(status="open").exclude(client=user).exclude(client__restriction__in=("suspend", "ban")).exclude(client_id__in=_blocked_ids(user)).select_related("client")[:300]
    for g in qs:
        pct, hit = score(gig_terms(g), have)
        if pct:
            out.append((g, pct, hit))
    out.sort(key=lambda x: (-x[1], -x[0].created.timestamp()))
    return out[:limit]


def available_freelancers(exclude=None):
    qs = FreelanceProfile.objects.filter(available=True, user__is_active=True).exclude(user__restriction__in=("suspend", "ban")).select_related("user")
    return qs.exclude(user=exclude) if exclude else qs


def matching_freelancers(gig, limit=6):
    """Available freelancers that fit this gig. -> list of (FreelanceProfile, percent, matched)"""
    want = gig_terms(gig)
    if not want:
        return []
    skip = _blocked_ids(gig.client) | {gig.client_id}
    skip |= set(gig.proposals.values_list("freelancer_id", flat=True))
    pool = list(available_freelancers().exclude(user_id__in=skip)[:400])
    have = {}
    for uid, name in Skill.objects.filter(user_id__in=[f.user_id for f in pool]).values_list("user_id", "name"):
        have.setdefault(uid, set()).add(_norm(name))
    out = []
    for f in pool:
        pct, hit = score(want, have.get(f.user_id, set()))
        if pct:
            out.append((f, pct, hit))
    out.sort(key=lambda x: (-x[1], -x[0].updated.timestamp()))
    return out[:limit]


def suggestions_for_finder(user, per_gig=3, limit=6):
    """Freelancers to suggest to a client who has open gigs. -> list of (FreelanceProfile, percent, matched, gig)"""
    seen, out = set(), []
    for g in Gig.objects.filter(client=user, status="open")[:5]:
        for f, pct, hit in matching_freelancers(g, per_gig):
            if f.user_id not in seen:
                seen.add(f.user_id)
                out.append((f, pct, hit, g))
    out.sort(key=lambda x: -x[1])
    return out[:limit]


# ---------- notifications ----------
def notify_gig_matches(gig, limit=5):
    n = 0
    for f, pct, hit in matching_freelancers(gig, limit):
        if pct >= 50:
            notify(f.user, gig.client, "gig_match", link=gig.get_absolute_url(), note=gig.title[:60])
            n += 1
    return n


def notify_finders(freelance, limit=5):
    """A freelancer just became available: tell clients with a matching open gig (at most once a day)."""
    now = timezone.now()
    if freelance.last_alert and now - freelance.last_alert < timedelta(hours=24):
        return 0
    have = user_terms(freelance.user)
    blocked = _blocked_ids(freelance.user)
    sent, done = 0, set()
    for g in Gig.objects.filter(status="open").exclude(client=freelance.user).exclude(client_id__in=blocked).select_related("client")[:300]:
        if g.client_id in done:
            continue
        pct, hit = score(gig_terms(g), have)
        if pct >= 50 and not g.proposals.filter(freelancer=freelance.user).exists():
            notify(g.client, freelance.user, "freelancer_match", link=freelance.user.get_absolute_url(), note=g.title[:60])
            done.add(g.client_id)
            sent += 1
            if sent >= limit:
                break
    freelance.last_alert = now
    freelance.save(update_fields=["last_alert"])
    return sent


def invite(gig, freelancer):
    obj, created = GigInvite.objects.get_or_create(gig=gig, freelancer=freelancer)
    if created:
        notify(freelancer, gig.client, "gig_invite", link=gig.get_absolute_url(), note=gig.title[:60])
    return created
