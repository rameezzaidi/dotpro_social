"""Moderation logic: reports (weighted by reporter credibility), blocks, the strike ladder,
sanctions with lazy auto-expiry, and appeals judged by a second moderator."""
from core.richtext import to_text
import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from notifications.services import notify

from .models import REASONS, SEVERE, Appeal, ModLog, Report, Sanction, UserBlock

User = get_user_model()
SYSTEM_EMAIL = "trust-safety@pronet.invalid"
SEVERITY = {"limit": 1, "suspend": 2, "ban": 3}
LADDER = [("warning", None), ("limit", 3), ("suspend", 7), ("suspend", 30), ("ban", None)]
RULE_LABEL = dict(REASONS)


# ------------------------------------------------------------------ actors, log
def system_actor():
    """Moderation alerts come from 'ProNet Trust & Safety', never from an individual moderator (protects staff)."""
    u = User.objects.filter(email=SYSTEM_EMAIL).first()
    if not u:
        u = User(email=SYSTEM_EMAIL, first_name="ProNet", last_name="Trust & Safety", is_active=False)
        u.set_unusable_password()
        u.save()
    return u


def log(actor, action, target, summary):
    ModLog.objects.create(actor=actor, action=action, target=target, summary=summary[:300])


# ------------------------------------------------------------------ blocks
def blocked_pair_ids(user):
    """Everyone I blocked + everyone who blocked me."""
    mine = set(UserBlock.objects.filter(blocker=user).values_list("blocked_id", flat=True))
    theirs = set(UserBlock.objects.filter(blocked=user).values_list("blocker_id", flat=True))
    return mine | theirs


def is_blocked_between(a, b):
    return UserBlock.objects.filter(Q(blocker=a, blocked=b) | Q(blocker=b, blocked=a)).exists()


def i_blocked(user, other):
    return UserBlock.objects.filter(blocker=user, blocked=other).exists()


def block_user(user, other):
    """Block: hides each other everywhere and removes any connection / pending request."""
    from network.services import find_connection

    if user.id == other.id:
        return False
    UserBlock.objects.get_or_create(blocker=user, blocked=other)
    conn = find_connection(user, other)
    while conn:
        conn.delete()
        conn = find_connection(user, other)
    return True


def unblock_user(user, other):
    UserBlock.objects.filter(blocker=user, blocked=other).delete()


def posts_for(qs, user):
    """Drop posts of blocked people, of suspended/banned authors and of posts hidden by moderation."""
    mine = UserBlock.objects.filter(blocker=user).values("blocked_id")
    theirs = UserBlock.objects.filter(blocked=user).values("blocker_id")
    return qs.exclude(author_id__in=mine).exclude(author_id__in=theirs).exclude(author__restriction__in=("suspend", "ban")).filter(mod_state="")


def users_for(qs, viewer):
    """People search / suggestions: no blocked people and no suspended/banned accounts."""
    mine = UserBlock.objects.filter(blocker=viewer).values("blocked_id")
    theirs = UserBlock.objects.filter(blocked=viewer).values("blocker_id")
    qs = qs.exclude(id__in=mine).exclude(id__in=theirs).filter(restriction="")
    # people who opted out of search stay hidden from strangers (their connections still see them)
    from network.services import connected_ids

    return qs.filter(Q(searchable=True) | Q(id__in=connected_ids(viewer)))


# ------------------------------------------------------------------ sanction state
def refresh_user_state(user):
    live = [s for s in Sanction.objects.filter(user=user, status="active", kind__in=SEVERITY) if s.is_live]
    if not live:
        restriction, until = "", None
    else:
        top = max(live, key=lambda s: SEVERITY[s.kind])
        same = [s for s in live if s.kind == top.kind]
        restriction = top.kind
        until = None if any(s.ends is None for s in same) else max(s.ends for s in same)
    User.objects.filter(pk=user.pk).update(restriction=restriction, restricted_until=until)
    user.restriction, user.restricted_until = restriction, until
    return restriction


def expire_due():
    """Mark finished sanctions as expired and restore their accounts."""
    now = timezone.now()
    n = 0
    for s in Sanction.objects.filter(status="active", ends__isnull=False, ends__lte=now).select_related("user"):
        s.status = "expired"
        s.save(update_fields=["status"])
        before = s.user.restriction
        refresh_user_state(s.user)
        if s.restricts and before and not s.user.restriction:
            notify(s.user, system_actor(), "mod_restored", link="/")
        log(None, "expired", s.user, f"{s.get_kind_display()} ended automatically")
        n += 1
    return n


_last_sweep = 0.0


def maybe_expire(interval=30):
    global _last_sweep
    if time.monotonic() - _last_sweep >= interval:
        _last_sweep = time.monotonic()
        expire_due()


def suggest_action(user, rule="other"):
    """Strike ladder: warning -> 3-day read-only -> 7-day suspension -> 30-day suspension -> permanent ban.
    Serious rules (scam, violence, hate, explicit) skip one step."""
    since = timezone.now() - timedelta(days=180)
    prior = Sanction.objects.filter(user=user, starts__gte=since).exclude(status="lifted").count()
    severe = rule in SEVERE
    kind, days = LADDER[min(prior + (1 if severe else 0), len(LADDER) - 1)]
    return {"kind": kind, "days": days, "prior": prior, "severe": severe}


def apply_sanction(user, kind, rule, reason, actor, days=None, note="", report=None):
    if user.is_staff or user.is_superuser:
        raise ValueError(_("Staff accounts cannot be sanctioned from here."))
    if user.id == actor.id:
        raise ValueError(_("You cannot sanction yourself."))
    if kind not in dict(Sanction.KINDS):
        raise ValueError(_("Unknown action."))
    reason = (reason or "").strip()
    if not reason:
        raise ValueError(_("Write the reason the user will see."))
    ends = None
    if kind in ("limit", "suspend"):
        try:
            days = int(days)
        except (TypeError, ValueError):
            days = 0
        if not 1 <= days <= 365:
            raise ValueError(_("Choose a duration between 1 and 365 days."))
        ends = timezone.now() + timedelta(days=days)
    with transaction.atomic():
        s = Sanction.objects.create(user=user, kind=kind, rule=rule if rule in RULE_LABEL else "other", reason=reason[:600], internal_note=(note or "")[:600], ends=ends, issued_by=actor)
        refresh_user_state(user)
        if report:
            report.sanction = s
            report.save(update_fields=["sanction"])
        notify(user, system_actor(), f"mod_{kind}", link="/account/restricted/" if kind != "warning" else "/", note=str(RULE_LABEL.get(s.rule, "")))
        length = f" for {days} days" if ends else ""
        log(actor, f"sanction:{kind}", user, f"{s.get_kind_display()}{length} · rule: {RULE_LABEL.get(s.rule)} · {reason[:120]}")
    return s


def lift_sanction(s, actor, reason, appeal=False):
    if s.status == "lifted":
        return s
    s.status, s.lifted_by, s.lifted_at, s.lift_reason = "lifted", actor, timezone.now(), (reason or "")[:300]
    s.save(update_fields=["status", "lifted_by", "lifted_at", "lift_reason"])
    before = s.user.restriction
    refresh_user_state(s.user)
    if s.restricts and before and not s.user.restriction:
        notify(s.user, system_actor(), "mod_restored", link="/")
    log(actor, "lift", s.user, f"Lifted {s.get_kind_display()} · {reason[:120]}")
    return s


# ------------------------------------------------------------------ reports
def reporter_weight(user):
    """Credibility 0.25-2.0: reports that staff upheld raise it, false or overturned ones lower it.
    Verified (identity-checked) reporters get a small bonus because they are accountable."""
    done = Report.objects.filter(reporter=user).exclude(status="open")
    up = done.filter(status="upheld").count()
    bad = done.filter(status__in=("dismissed", "overturned")).count()
    w = 0.3 + 1.7 * (up + 1) / (up + bad + 2)
    if user.is_verified:
        w += 0.25
    return round(min(2.0, max(0.25, w)), 2)


def create_report(reporter, kind, obj, reason, details=""):
    """Returns (report, error). obj is a User, Post or Comment."""
    if reason not in RULE_LABEL:
        return None, _("Choose what is wrong.")
    if kind == "user":
        target, post, comment, snap = obj, None, None, obj.headline or ""
    elif kind == "post":
        target, post, comment, snap = obj.author, obj, None, to_text(obj.body)
    elif kind == "comment":
        target, post, comment, snap = obj.author, None, obj, obj.body
    elif kind == "article":
        target, post, comment, snap = obj.author, None, None, obj.title
    else:
        return None, _("You cannot report this.")
    if target.id == reporter.id:
        return None, _("You cannot report yourself.")
    if target.email == SYSTEM_EMAIL or target.is_staff:
        return None, _("This account cannot be reported.")
    since = timezone.now() - timedelta(days=1)
    if Report.objects.filter(reporter=reporter, created__gte=since).count() >= settings.MODERATION_MAX_REPORTS_PER_DAY:
        return None, _("You have reached today's report limit. Please try again tomorrow.")
    key = f"{kind}:{obj.pk}"
    if Report.objects.filter(reporter=reporter, target_key=key, status="open").exists():
        return None, _("You already reported this. Our team is reviewing it.")
    try:
        with transaction.atomic():
            r = Report.objects.create(
                reporter=reporter, target_user=target, post=post, comment=comment, target_key=key,
                snapshot=(snap or "")[:300], reason=reason, details=(details or "").strip()[:500], weight=reporter_weight(reporter),
            )
    except IntegrityError:
        return None, _("You already reported this. Our team is reviewing it.")
    if post is not None:
        autohide_check(post, r)
    return r, None


def autohide_check(post, report):
    """When distinct, credible reporters add up to the threshold, hide the post until staff look at it."""
    if post.mod_state:
        return False
    rows = Report.objects.filter(target_key=f"post:{post.pk}", status="open").values_list("reporter_id", "weight")
    total = sum(w for _rid, w in rows)  # one open report per reporter, so every row is a different person
    if total < settings.MODERATION_AUTOHIDE_WEIGHT:
        return False
    post.mod_state = "review"
    post.save(update_fields=["mod_state"])
    actor = system_actor()
    notify(post.author, actor, "mod_hidden", link=post.get_absolute_url())
    for staff in User.objects.filter(is_staff=True, is_active=True)[:20]:
        notify(staff, actor, "mod_autohide", link=report.get_absolute_url(), note=to_text(post.body)[:60])
    log(None, "autohide", post.author, f"Post {post.pk} hidden after reports (weight {total:.1f})")
    return True


def close_reports(key, status, actor, resolution, sanction=None):
    reps = list(Report.objects.filter(target_key=key, status="open").select_related("reporter"))
    now = timezone.now()
    sysu = system_actor()
    for r in reps:
        r.status, r.handled_by, r.handled_at, r.resolution = status, actor, now, (resolution or "")[:300]
        if sanction:
            r.sanction = sanction
        r.save(update_fields=["status", "handled_by", "handled_at", "resolution", "sanction"])
        notify(r.reporter, sysu, "mod_report_done", link="/reports/mine/")
    return reps


def decide_report(report, actor, action, rule, reason, days=None, note="", remove_content=False):
    """One decision settles every open report about the same thing. action: dismiss|remove|warning|limit|suspend|ban"""
    if report.status != "open":
        raise ValueError(_("This report was already handled."))
    key, target = report.target_key, report.target_user
    with transaction.atomic():
        if action == "dismiss":
            if report.post_id and report.post.mod_state == "review":
                report.post.mod_state = ""
                report.post.save(update_fields=["mod_state"])
                notify(target, system_actor(), "mod_restored", link=report.post.get_absolute_url(), note="post is visible again")
            close_reports(key, "dismissed", actor, note or "No violation found")
            log(actor, "dismiss", target, f"Dismissed reports on {key}")
            return None
        sanction = None
        if action in dict(Sanction.KINDS):
            sanction = apply_sanction(target, action, rule, reason, actor, days=days, note=note, report=report)
        elif action != "remove":
            raise ValueError(_("Unknown action."))
        if action == "remove" and not (reason or "").strip():
            raise ValueError(_("Write the reason the user will see."))
        if remove_content or action == "remove":
            remove_reported_content(report, actor, reason)
        close_reports(key, "upheld", actor, note or reason, sanction=sanction)
        log(actor, f"report:{action}", target, f"Upheld reports on {key} · {RULE_LABEL.get(rule, '')}")
    return sanction


def remove_reported_content(report, actor, reason):
    target = report.target_user
    if report.post_id:
        p = report.post
        p.mod_state = "removed"
        p.save(update_fields=["mod_state"])
        notify(target, system_actor(), "mod_content", link=p.get_absolute_url(), note=(reason or "")[:100])
        log(actor, "remove_post", target, f"Removed post {p.pk}")
    elif report.comment_id:
        c = report.comment
        snippet = c.body[:80]
        c.delete()
        notify(target, system_actor(), "mod_content", link="/", note=(reason or "")[:100])
        log(actor, "remove_comment", target, f"Removed a comment: {snippet}")


# ------------------------------------------------------------------ appeals
def appeal_block_reason(sanction):
    """None when the user may appeal now, else the reason (already translated)."""
    if sanction.status != "active":
        return _("This decision is no longer active.")
    appeals = list(sanction.appeals.all())
    if any(a.status == "pending" for a in appeals):
        return _("Your appeal is already waiting for review.")
    if len(appeals) >= settings.MODERATION_APPEAL_MAX:
        return _("You have used all appeals for this decision.")
    if appeals:
        last = max(a.reviewed or a.created for a in appeals)
        wait = last + timedelta(hours=settings.MODERATION_APPEAL_COOLDOWN_HOURS)
        if wait > timezone.now():
            return _("You can appeal again after %(t)s.") % {"t": timezone.localtime(wait).strftime("%d %b, %H:%M")}
    return None


def create_appeal(user, sanction, message, evidence=None):
    from verification.services import looks_like_image

    if sanction.user_id != user.id:
        return None, _("This decision is not on your account.")
    block = appeal_block_reason(sanction)
    if block:
        return None, block
    message = (message or "").strip()
    if len(message) < 20:
        return None, _("Please explain in at least a few sentences why this decision is wrong.")
    a = Appeal(sanction=sanction, user=user, message=message[:1500])
    if evidence:
        if evidence.size > settings.MODERATION_EVIDENCE_MAX_MB * 1024 * 1024:
            return None, _("The evidence image is too large.")
        head = evidence.read(16)
        evidence.seek(0)
        if not looks_like_image(head):
            return None, _("Evidence must be a JPG, PNG or WebP image.")
    try:
        with transaction.atomic():
            a.save()
            if evidence:
                a.evidence.save(evidence.name, evidence, save=True)
    except IntegrityError:
        return None, _("Your appeal is already waiting for review.")
    actor = user
    for staff in User.objects.filter(is_staff=True, is_active=True)[:20]:
        notify(staff, actor, "mod_appeal_new", link=a.get_absolute_url())
    log(user, "appeal", user, f"Appeal filed against {sanction.get_kind_display()}")
    return a, None


def can_decide_appeal(actor, appeal):
    """Four-eyes: the moderator who made the decision does not judge the appeal (unless nobody else exists)."""
    if not settings.MODERATION_FOUR_EYES:
        return True
    issuer = appeal.sanction.issued_by_id
    if issuer is None or issuer != actor.id:
        return True
    others = User.objects.filter(is_staff=True, is_active=True).exclude(id__in=[actor.id]).exclude(email=SYSTEM_EMAIL).exists()
    return not others


def decide_appeal(appeal, actor, accept, note):
    if appeal.status != "pending":
        raise ValueError(_("This appeal was already decided."))
    if not can_decide_appeal(actor, appeal):
        raise ValueError(_("Another moderator must review this appeal, because you made the original decision."))
    note = (note or "").strip()[:500]
    if not accept and not note:
        raise ValueError(_("Explain to the user why the decision stays."))
    s = appeal.sanction
    with transaction.atomic():
        appeal.status = "accepted" if accept else "rejected"
        appeal.reviewer, appeal.reviewed, appeal.reviewer_note = actor, timezone.now(), note
        appeal.save(update_fields=["status", "reviewer", "reviewed", "reviewer_note"])
        sysu = system_actor()
        if accept:
            lift_sanction(s, actor, note or "Appeal accepted", appeal=True)
            for r in s.reports.all():  # these reports were wrong: reporter credibility drops, hidden post returns
                if r.status == "upheld":
                    r.status = "overturned"
                    r.save(update_fields=["status"])
                if r.post_id and r.post.mod_state == "removed":
                    r.post.mod_state = ""
                    r.post.save(update_fields=["mod_state"])
            notify(appeal.user, sysu, "mod_appeal_ok", link="/")
        else:
            notify(appeal.user, sysu, "mod_appeal_no", link="/account/restricted/", note=note[:100])
        log(actor, "appeal:accepted" if accept else "appeal:rejected", appeal.user, note[:200] or "Appeal accepted")
    # a sanction can no longer be appealed after the final rejection (limit reached) or after it was lifted
    return appeal
