"""Ads Manager: create (wallet-funded), deliver, count, settle.

Billing is per 1000 impressions (CPM). The whole budget is taken from the wallet when the campaign is created; the part that was
not spent is refunded when the campaign ends or is stopped. All counters use atomic updates, so two viewers never overspend a budget.
"""
import random
from datetime import timedelta
from decimal import ROUND_DOWN, ROUND_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from .models import AdCampaign, AdDay, AdSeen

CENT = Decimal("0.01")
FREQ_CAP_PER_DAY = 3


class AdError(Exception):
    pass


def cpm():
    return Decimal(str(settings.ADS_CPM))


def unit_cost(c):
    return c.cpm / Decimal(1000)


def estimate(budget, days=1):
    """(impressions, people) the budget should buy."""
    imps = int(Decimal(str(budget)) / cpm() * 1000) if cpm() else 0
    return imps, int(imps / 1.6)


def clean_countries(values):
    from core import tz

    valid = {c for c, _n in tz.countries()}
    return sorted({v.upper() for v in values if v.upper() in valid})


def clean_skills(text):
    return ", ".join(dict.fromkeys(s.strip()[:40] for s in (text or "").split(",") if s.strip()))[:300]


@transaction.atomic
def create_campaign(owner, objective, target, name, headline, cta, countries, skills, network_only, budget, days, daily_budget=None):
    from creator.services import WalletError, _debit, _tx

    if owner.restriction in ("limit", "suspend", "ban"):
        raise AdError("Your account cannot run ads right now.")
    budget = Decimal(str(budget)).quantize(CENT)
    lo, hi = Decimal(str(settings.ADS_MIN_BUDGET)), Decimal(str(settings.ADS_MAX_BUDGET))
    if not lo <= budget <= hi:
        raise AdError(f"Budget must be between {lo} and {hi}.")
    if not 1 <= int(days) <= 90:
        raise AdError("Choose a duration of 1 to 90 days.")
    days = int(days)
    even = (budget / days).quantize(CENT, ROUND_UP)
    daily = Decimal(str(daily_budget)).quantize(CENT) if daily_budget else even
    daily = max(daily, Decimal("0.01"))
    kw = {"post": None, "company": None, "lead_form": None}
    if objective == AdCampaign.POST:
        if target.author_id != owner.id or target.group_id or target.audience != "public":
            raise AdError("You can boost your own public posts.")
        kw["post"] = target
    elif objective == AdCampaign.PAGE:
        if not target.can_manage(owner):
            raise AdError("You can only promote a Page you manage.")
        kw["company"] = target
    elif objective == AdCampaign.LEADS:
        if target.owner_id != owner.id or not target.is_active:
            raise AdError("Choose one of your active lead forms.")
        kw["lead_form"] = target
    elif objective != AdCampaign.PROFILE:
        raise AdError("Unknown objective.")
    try:
        _debit(owner, budget)
    except WalletError:
        raise AdError("Not enough wallet balance. Top up your wallet first.")
    now = timezone.now()
    c = AdCampaign.objects.create(
        owner=owner, name=(name or "Campaign").strip()[:100], objective=objective, headline=(headline or "").strip()[:90], cta=cta if cta in dict(AdCampaign.CTAS) else "learn",
        countries="," + ",".join(clean_countries(countries)) + "," if countries else "", skills=clean_skills(skills), network_only=bool(network_only),
        budget=budget, daily_budget=daily, cpm=cpm(), starts=now, ends=now + timedelta(days=days), **kw)
    _tx(owner, "ad_spend", -budget, note=f"Ad: {c.name}"[:200])
    return c


def _refund(c):
    """Give the unspent part of the budget back to the wallet (once)."""
    from creator.services import _credit, _tx

    c.refresh_from_db(fields=["spent", "refunded", "budget"])
    back = (c.budget - c.spent - c.refunded).quantize(CENT, ROUND_DOWN)
    if back > 0:
        _credit(c.owner, back)
        _tx(c.owner, "ad_refund", back, note=f"Ad budget refund: {c.name}"[:200])
        AdCampaign.objects.filter(pk=c.pk).update(refunded=F("refunded") + back)
    return back


@transaction.atomic
def finish(c, status):
    """completed / stopped: close it and refund what was not spent."""
    locked = AdCampaign.objects.select_for_update().get(pk=c.pk)
    if locked.status in (AdCampaign.COMPLETED, AdCampaign.STOPPED):
        return 0
    AdCampaign.objects.filter(pk=c.pk).update(status=status)
    back = _refund(locked)
    if status == AdCampaign.COMPLETED:
        from moderation.services import system_actor
        from notifications.services import notify

        try:
            notify(locked.owner, system_actor(), "ad_done", link=locked.get_absolute_url(), note=locked.name[:100])
        except Exception:
            pass
    return back


def settle_due(owner=None):
    """Close campaigns whose time or budget ran out. Cheap, safe to call often."""
    qs = AdCampaign.objects.filter(status__in=[AdCampaign.ACTIVE, AdCampaign.PAUSED])
    if owner is not None:
        qs = qs.filter(owner=owner)
    n = 0
    now = timezone.now()
    for c in qs.select_related("owner")[:200]:
        if c.ends <= now or c.remaining < unit_cost(c):
            finish(c, AdCampaign.COMPLETED)
            n += 1
    return n


def set_status(c, status):
    if status == "stopped":
        return finish(c, AdCampaign.STOPPED)
    if c.status in (AdCampaign.ACTIVE, AdCampaign.PAUSED) and status in ("active", "paused"):
        AdCampaign.objects.filter(pk=c.pk).update(status=status)
    return 0


@transaction.atomic
def add_budget(c, amount):
    from creator.services import WalletError, _debit, _tx

    amount = Decimal(str(amount)).quantize(CENT)
    if c.status not in (AdCampaign.ACTIVE, AdCampaign.PAUSED) or amount <= 0:
        raise AdError("This campaign cannot take more budget.")
    try:
        _debit(c.owner, amount)
    except WalletError:
        raise AdError("Not enough wallet balance. Top up your wallet first.")
    AdCampaign.objects.filter(pk=c.pk).update(budget=F("budget") + amount, daily_budget=F("daily_budget") + amount / 7)
    _tx(c.owner, "ad_spend", -amount, note=f"Ad budget added: {c.name}"[:200])


# ---------------------------------------------------------------- delivery
def _eligible(c, user, my_skills, network, followed_company_ids):
    if c.owner_id == user.id:
        return False
    if c.country_list and (user.country or "").upper() not in c.country_list:
        return False
    if c.skill_list and not any(s.lower() in my_skills for s in c.skill_list):
        return False
    if c.network_only and c.owner_id not in network and not (c.company_id and c.company_id in followed_company_ids):
        return False
    if c.objective == AdCampaign.PAGE and c.company_id in followed_company_ids:
        return False
    return True


def candidates(user, today=None):
    today = today or timezone.localdate()
    now = timezone.now()
    live = AdCampaign.objects.filter(status=AdCampaign.ACTIVE, starts__lte=now, ends__gt=now).exclude(owner=user).filter(spent__lt=F("budget"))
    live = live.exclude(owner__restriction__in=("limit", "suspend", "ban"))
    return [c for c in live.select_related("owner", "post", "company", "lead_form")[:120] if c.remaining >= unit_cost(c)][:60]


def pick(user, count=1, today=None):
    """Up to `count` ads for this viewer: targeting, daily budget, frequency cap, blocks and hidden ads all respected."""
    from moderation.models import UserBlock
    from network.services import connected_ids

    today = today or timezone.localdate()
    settle_due()
    pool = list(candidates(user, today))
    if not pool:
        return []
    blocked = set(UserBlock.objects.filter(blocker=user).values_list("blocked_id", flat=True)) | set(UserBlock.objects.filter(blocked=user).values_list("blocker_id", flat=True))
    my_skills = {n.lower() for n in user.skills.values_list("name", flat=True)}
    network = connected_ids(user)
    followed = set(user.followed_companies.values_list("id", flat=True))
    ids = [c.id for c in pool]
    seen = {s.campaign_id: s for s in AdSeen.objects.filter(user=user, campaign_id__in=ids)}
    spent_today = {d.campaign_id: d.spent for d in AdDay.objects.filter(campaign_id__in=ids, day=today)}
    ok = []
    for c in pool:
        if c.owner_id in blocked or not _eligible(c, user, my_skills, network, followed):
            continue
        if c.post_id and not _post_ok(c, user):
            continue
        if c.objective == AdCampaign.LEADS and (not c.lead_form.is_active):
            continue
        s = seen.get(c.id)
        if s and (s.hidden or (s.day == today and s.day_count >= FREQ_CAP_PER_DAY)):
            continue
        if spent_today.get(c.id, Decimal("0")) + unit_cost(c) > c.daily_budget:
            continue
        ok.append(c)
    # favour campaigns with more budget left, but keep it varied
    random.shuffle(ok)
    ok.sort(key=lambda c: -float(c.remaining / max(c.budget, Decimal("1"))) * random.uniform(0.6, 1.0))
    return ok[:count]


def _post_ok(c, user):
    from feed.services import visible_to
    from feed.models import Post

    return visible_to(Post.objects.filter(pk=c.post_id), user).exists()


def record_impression(c, user, today=None):
    today = today or timezone.localdate()
    cost = unit_cost(c)
    with transaction.atomic():
        ok = AdCampaign.objects.filter(pk=c.pk, status=AdCampaign.ACTIVE, spent__lte=F("budget") - cost).update(spent=F("spent") + cost)
        if not ok:
            return False
        day, _created = AdDay.objects.get_or_create(campaign=c, day=today)
        AdDay.objects.filter(pk=day.pk).update(impressions=F("impressions") + 1, spent=F("spent") + cost)
        s, _c = AdSeen.objects.get_or_create(campaign=c, user=user, defaults={"day": today})
        if s.day != today:
            AdSeen.objects.filter(pk=s.pk).update(day=today, day_count=1, count=F("count") + 1)
        else:
            AdSeen.objects.filter(pk=s.pk).update(count=F("count") + 1, day_count=F("day_count") + 1)
    return True


def record_click(c, user, today=None):
    today = today or timezone.localdate()
    day, _c = AdDay.objects.get_or_create(campaign=c, day=today)
    s, _n = AdSeen.objects.get_or_create(campaign=c, user=user, defaults={"day": today})
    if not s.clicked:                                # one click per member counts, so repeat clicks cannot inflate the numbers
        AdSeen.objects.filter(pk=s.pk).update(clicked=True)
        AdDay.objects.filter(pk=day.pk).update(clicks=F("clicks") + 1)


def record_result(campaign_id, expect_form=None, expect_company=None, today=None):
    """A lead was submitted / a Page was followed because of an ad."""
    today = today or timezone.localdate()
    c = AdCampaign.objects.filter(pk=campaign_id).first()
    if not c:
        return
    if expect_form is not None and c.lead_form_id != expect_form:
        return
    if expect_company is not None and c.company_id != expect_company:
        return
    day, _c = AdDay.objects.get_or_create(campaign=c, day=today)
    AdDay.objects.filter(pk=day.pk).update(results=F("results") + 1)


def hide(c, user):
    s, _c = AdSeen.objects.get_or_create(campaign=c, user=user)
    AdSeen.objects.filter(pk=s.pk).update(hidden=True)


# ---------------------------------------------------------------- reports
def totals(qs_days, campaigns=None):
    a = qs_days.aggregate(i=Sum("impressions"), c=Sum("clicks"), r=Sum("results"), s=Sum("spent"))
    imps, clicks, results = a["i"] or 0, a["c"] or 0, a["r"] or 0
    spent = (a["s"] or Decimal("0")).quantize(CENT)
    reach = AdSeen.objects.filter(campaign__in=campaigns, count__gt=0).count() if campaigns is not None else 0
    return {
        "impressions": imps, "clicks": clicks, "results": results, "spent": spent, "reach": reach,
        "ctr": round(100 * clicks / imps, 2) if imps else 0,
        "cpr": (spent / results).quantize(CENT) if results else None,
        "cpc": (spent / clicks).quantize(CENT) if clicks else None,
    }


def series(qs_days, since, until):
    """[{day, impressions, clicks, results, spent}] for every day in range (zeros included) for the charts."""
    rows = {d["day"]: d for d in qs_days.values("day").annotate(i=Sum("impressions"), c=Sum("clicks"), r=Sum("results"), s=Sum("spent"))}
    out, d = [], since
    while d <= until:
        r = rows.get(d)
        out.append({"day": d, "impressions": r["i"] if r else 0, "clicks": r["c"] if r else 0, "results": r["r"] if r else 0, "spent": float(r["s"]) if r else 0.0})
        d += timedelta(days=1)
    return out
