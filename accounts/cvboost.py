"""CV boost + recruiter matching. A published CV can be found by recruiters; a boosted one ranks higher."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import CVBoost, CVProfile


class BoostError(Exception):
    pass


def price():
    return Decimal(str(settings.CV_BOOST_PRICE)).quantize(Decimal("0.01"))


def _month_start():
    n = timezone.now()
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def active(user):
    return CVBoost.objects.filter(user=user, starts__lte=timezone.now(), ends__gt=timezone.now()).order_by("-ends").first()


def free_left(user):
    used = CVBoost.objects.filter(user=user, paid=0, starts__gte=_month_start()).count()
    return max(0, settings.CV_BOOST_FREE_PER_MONTH - used)


@transaction.atomic
def boost(user, use_wallet=False):
    """Starts a boost. Free one if any is left (and the member did not insist on paying), else charges the wallet."""
    cv = CVProfile.objects.select_for_update().filter(user=user).first()
    if not cv or not cv.published:
        raise BoostError(_("Publish your CV first. Only published CVs can be boosted."))
    if active(user):
        raise BoostError(_("Your CV is already boosted."))
    paid = Decimal("0")
    if free_left(user) <= 0 or use_wallet:
        from creator import services as wallet

        paid = price()
        try:
            wallet._debit(user, paid)
        except wallet.WalletError:
            raise BoostError(_("Not enough wallet balance. A boost costs %(p)s.") % {"p": paid})
        wallet._tx(user, "cv_boost", -paid, note="CV boost")
    now = timezone.now()
    return CVBoost.objects.create(user=user, starts=now, ends=now + timedelta(days=settings.CV_BOOST_DAYS), paid=paid)


# ------------------------------------------------------------------ recruiter side
def _words(text):
    import re

    return {w for w in re.findall(r"[a-z0-9+#.]{3,}", (text or "").lower()) if w not in {"the", "and", "for", "with", "senior", "junior", "lead"}}


def score(cv, job, boosted_ids):
    """(0-100 relevance, matched skills, missing skills). Relevance ignores boosts; ranking adds them separately."""
    from careers.services import match_score

    pct, matched, missing = match_score(cv.user, job.skills)
    role_text = " ".join([cv.target_role, cv.headline or cv.user.headline or ""] + [e.title for e in cv.user.experiences.all()[:4]])
    jw = _words(job.title)
    title = round(len(jw & _words(role_text)) * 100 / len(jw)) if jw else 0
    loc = 0
    here = (job.location or "").strip().lower()
    if job.workplace == "remote":
        loc = 100
    elif here and (here in (cv.user.location or "").lower() or here in (cv.desired_location or "").lower()):
        loc = 100
    if pct is None:           # job lists no skills: judge by title and place only
        rel = round(title * 0.75 + loc * 0.25)
    else:
        rel = round(pct * 0.65 + title * 0.25 + loc * 0.10)
    return rel, matched, missing


def candidates(job, viewer, limit=30):
    """Published CVs ranked for this job. Boosted CVs get a bonus but only when they are at least somewhat relevant."""
    from moderation.services import users_for

    from .models import User

    boosted = set(CVBoost.objects.filter(starts__lte=timezone.now(), ends__gt=timezone.now()).values_list("user_id", flat=True))
    allowed = users_for(User.objects.all(), viewer).exclude(pk=viewer.pk)
    cvs = (CVProfile.objects.filter(published=True, user__in=allowed).select_related("user").prefetch_related("user__experiences", "user__skills"))
    applied = set(job.applications.values_list("applicant_id", flat=True))
    rows = []
    for cv in cvs[:1500]:
        rel, matched, missing = score(cv, job, boosted)
        if rel < 15:
            continue
        is_b = cv.user_id in boosted
        rows.append({"cv": cv, "u": cv.user, "match": rel, "matched": matched, "missing": missing, "boosted": is_b,
                     "applied": cv.user_id in applied, "rank": rel + (25 if is_b else 0)})
    rows.sort(key=lambda r: (-r["rank"], -r["match"]))
    return rows[:limit]
