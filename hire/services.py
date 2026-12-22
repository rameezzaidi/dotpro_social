"""Escrow rules. Money moves only through creator.Wallet; every step is one atomic transaction."""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from creator import services as wallet
from creator.services import WalletError
from notifications.services import notify

from .models import Contract, Gig, Milestone, Proposal, TalentUnlock

CENT = Decimal("0.01")
AUTO_RELEASE_DAYS = 7


class HireError(Exception):
    pass


def fee_percent():
    return Decimal(str(getattr(settings, "HIRE_FEE_PERCENT", 8)))


def unlock_price():
    return Decimal(str(getattr(settings, "TALENT_UNLOCK_PRICE", 200)))


def _link(contract):
    return reverse("hire:contract", args=[contract.pk])


def _ok_user(user):
    if user.restriction:
        raise HireError(_("Your account is restricted right now."))


# ------------------------------------------------------------------ proposals
@transaction.atomic
def submit_proposal(gig, user, cover, price, days):
    from moderation.services import is_blocked_between

    _ok_user(user)
    if gig.client_id == user.id:
        raise HireError(_("You cannot bid on your own gig."))
    if gig.status != "open":
        raise HireError(_("This gig is no longer open."))
    if is_blocked_between(gig.client, user):
        raise HireError(_("You cannot bid on this gig."))
    p, created = Proposal.objects.update_or_create(gig=gig, freelancer=user, defaults={"cover": cover, "price": price, "days": days, "status": "pending"})
    if created:
        notify(gig.client, user, "gig_proposal", link=gig.get_absolute_url(), note=gig.title[:60])
    return p


@transaction.atomic
def accept_proposal(proposal, client):
    gig = proposal.gig
    if gig.client_id != client.id:
        raise HireError(_("Only the client can accept a proposal."))
    if gig.status != "open" or proposal.status != "pending":
        raise HireError(_("This proposal can no longer be accepted."))
    _ok_user(client)
    c = Contract.objects.create(gig=gig, client=client, freelancer=proposal.freelancer, amount=proposal.price, fee_percent=fee_percent())
    Milestone.objects.create(contract=c, title=_("Full project"), amount=proposal.price, order=0)
    gig.status = "in_progress"
    gig.save(update_fields=["status"])
    proposal.status = "accepted"
    proposal.save(update_fields=["status"])
    gig.proposals.exclude(pk=proposal.pk).filter(status="pending").update(status="rejected")
    notify(proposal.freelancer, client, "gig_accepted", link=_link(c), note=gig.title[:60])
    return c


# ------------------------------------------------------------------ milestones
@transaction.atomic
def set_milestones(contract, client, rows):
    """rows: [(title, amount)] that must add up to the contract amount. Only before anything is funded."""
    if contract.client_id != client.id or contract.status != "active":
        raise HireError(_("Not allowed."))
    if contract.milestones.exclude(status="pending").exists():
        raise HireError(_("Milestones cannot be changed after funding has started."))
    rows = [(t.strip()[:120], Decimal(a).quantize(CENT)) for t, a in rows if t and t.strip() and a]
    if not 1 <= len(rows) <= 6:
        raise HireError(_("Use 1 to 6 milestones."))
    if any(a <= 0 for _t, a in rows) or sum(a for _t, a in rows) != contract.amount:
        raise HireError(_("Milestone amounts must add up to %(amount)s.") % {"amount": contract.amount})
    contract.milestones.all().delete()
    Milestone.objects.bulk_create([Milestone(contract=contract, title=t, amount=a, order=i) for i, (t, a) in enumerate(rows)])


def _get(m_id, for_update=True):
    qs = Milestone.objects.select_related("contract__client", "contract__freelancer", "contract__gig")
    return qs.get(pk=m_id)


@transaction.atomic
def fund(milestone, client):
    m, c = _get(milestone.pk), milestone.contract
    if c.client_id != client.id or c.status != "active":
        raise HireError(_("Only the client can fund this."))
    if m.status != "pending":
        raise HireError(_("This milestone is already funded."))
    _ok_user(client)
    try:
        wallet._debit(client, m.amount)
    except WalletError:
        raise HireError(_("Your wallet balance is too low. Add funds first."))
    wallet._tx(client, "escrow_fund", -m.amount, note="%s: %s" % (c.gig.title[:80], m.title[:60]))
    m.status = "funded"
    m.save(update_fields=["status"])
    notify(c.freelancer, client, "gig_funded", link=_link(c), note=m.title[:60])


@transaction.atomic
def submit_work(milestone, freelancer, note=""):
    m = _get(milestone.pk)
    c = m.contract
    if c.freelancer_id != freelancer.id or c.status != "active":
        raise HireError(_("Not allowed."))
    if m.status != "funded":
        raise HireError(_("Work can only be submitted for a funded milestone."))
    m.status, m.note, m.submitted_at = "submitted", (note or "")[:1000], timezone.now()
    m.save(update_fields=["status", "note", "submitted_at"])
    notify(c.client, freelancer, "gig_submitted", link=_link(c), note=m.title[:60])


@transaction.atomic
def request_revision(milestone, client, note=""):
    m = _get(milestone.pk)
    if m.contract.client_id != client.id or m.status != "submitted":
        raise HireError(_("Not allowed."))
    m.status, m.note, m.submitted_at = "funded", (note or "")[:1000], None
    m.save(update_fields=["status", "note", "submitted_at"])
    notify(m.contract.freelancer, client, "gig_revision", link=_link(m.contract), note=m.title[:60])


def _finish_if_done(c):
    if not c.milestones.exclude(status__in=("released", "refunded")).exists():
        paid = c.milestones.filter(status="released").exists()
        c.status = "completed" if paid else "cancelled"
        c.completed = timezone.now()
        c.save(update_fields=["status", "completed"])
        c.gig.status = "completed" if paid else "closed"
        c.gig.save(update_fields=["status"])


def _release(m, actor, auto=False):
    c = m.contract
    fee = (m.amount * c.fee_percent / 100).quantize(CENT, ROUND_HALF_UP)
    net = m.amount - fee
    wallet._credit(c.freelancer, net)
    wallet._tx(c.freelancer, "escrow_release", net, fee=fee, note="%s: %s" % (c.gig.title[:80], m.title[:60]))
    m.status = "released"
    m.save(update_fields=["status"])
    _finish_if_done(c)
    notify(c.freelancer, actor, "gig_released", link=_link(c), note=("%s" % net))


def _refund(m, actor):
    c = m.contract
    wallet._credit(c.client, m.amount)
    wallet._tx(c.client, "escrow_refund", m.amount, note="%s: %s" % (c.gig.title[:80], m.title[:60]))
    m.status = "refunded"
    m.save(update_fields=["status"])
    _finish_if_done(c)
    notify(c.client, actor, "gig_refunded", link=_link(c), note=m.title[:60])


@transaction.atomic
def release(milestone, client):
    m = _get(milestone.pk)
    if m.contract.client_id != client.id:
        raise HireError(_("Only the client can release payment."))
    if m.status not in ("funded", "submitted"):
        raise HireError(_("Nothing to release."))
    _release(m, client)


@transaction.atomic
def refund_by_freelancer(milestone, freelancer):
    m = _get(milestone.pk)
    if m.contract.freelancer_id != freelancer.id or m.status not in ("funded", "submitted"):
        raise HireError(_("Not allowed."))
    _refund(m, freelancer)


@transaction.atomic
def dispute(milestone, user, reason):
    m = _get(milestone.pk)
    c = m.contract
    if user.id not in (c.client_id, c.freelancer_id) or m.status not in ("funded", "submitted"):
        raise HireError(_("Not allowed."))
    if not (reason or "").strip():
        raise HireError(_("Please explain the problem."))
    m.status, m.note, m.disputed_by = "disputed", reason.strip()[:1000], user
    m.save(update_fields=["status", "note", "disputed_by"])
    notify(c.other(user), user, "gig_disputed", link=_link(c), note=m.title[:60])


@transaction.atomic
def resolve_dispute(milestone, staff_user, pay_freelancer):
    """Called from the admin: staff decides who gets the escrowed money."""
    m = _get(milestone.pk)
    if m.status != "disputed":
        raise HireError(_("Not in dispute."))
    if pay_freelancer:
        _release(m, staff_user)
    else:
        _refund(m, staff_user)


def auto_release_overdue(now=None):
    """Submitted work the client ignored for AUTO_RELEASE_DAYS days is paid out."""
    now = now or timezone.now()
    n = 0
    for m in Milestone.objects.filter(status="submitted", submitted_at__lte=now - timedelta(days=AUTO_RELEASE_DAYS)).select_related("contract__client", "contract__freelancer", "contract__gig"):
        with transaction.atomic():
            m = _get(m.pk)
            if m.status == "submitted":
                _release(m, m.contract.client, auto=True)
                n += 1
    return n


def escrow_held(user):
    """Money of `user` (as client) that currently sits in escrow."""
    from django.db.models import Sum

    return Milestone.objects.filter(contract__client=user, status__in=("funded", "submitted", "disputed")).aggregate(s=Sum("amount"))["s"] or Decimal("0")


def contracts_for(user):
    return Contract.objects.filter(Q(client=user) | Q(freelancer=user)).select_related("gig", "client", "freelancer")


# ------------------------------------------------------------------ verified talent
def verified_talent(viewer):
    """Listed members who passed at least one skill test, with their best result per test."""
    from django.db.models import Max

    from accounts.models import User
    from moderation.services import users_for
    from proof.models import Attempt

    qs = users_for(User.objects.filter(talent__listed=True, attempts__passed=True).distinct(), viewer).exclude(pk=viewer.pk)
    return qs.select_related("talent")


def passed_tests(users):
    """{user_id: [(skill, score)]} best passed score per skill test."""
    from proof.models import Attempt

    out = {}
    best = {}
    for a in Attempt.objects.filter(user__in=users, passed=True).select_related("assessment"):
        key = (a.user_id, a.assessment_id)
        if key not in best or a.score > best[key][1]:
            best[key] = (a.assessment.skill_name, a.score)
    for (uid, _aid), v in best.items():
        out.setdefault(uid, []).append(v)
    for v in out.values():
        v.sort(key=lambda x: -x[1])
    return out


@transaction.atomic
def unlock_talent(employer, candidate):
    _ok_user(employer)
    if not getattr(candidate, "talent", None) or not candidate.talent.listed:
        raise HireError(_("This member is not listed."))
    if TalentUnlock.objects.filter(employer=employer, candidate=candidate).exists():
        return False
    price = unlock_price()
    try:
        wallet._debit(employer, price)
    except WalletError:
        raise HireError(_("Your wallet balance is too low. Add funds first."))
    wallet._tx(employer, "talent_unlock", -price, note="Unlocked %s" % candidate.full_name[:60])
    TalentUnlock.objects.create(employer=employer, candidate=candidate, price=price)
    notify(candidate, employer, "talent_unlock", link=employer.get_absolute_url())
    return True


# =================================================================== Pay-per-Result Hiring
from .models import ResultHire  # noqa: E402

RESULT_REPORT_GRACE_DAYS = 3


def result_fee_percent():
    return Decimal(str(getattr(settings, "RESULT_FEE_PERCENT", 8)))


def _rlink(r):
    return reverse("hire:result", args=[r.pk])


@transaction.atomic
def result_offer(employer, candidate, job, position, monthly_salary, hold_days):
    from moderation.services import is_blocked_between

    _ok_user(employer)
    if employer.id == candidate.id:
        raise HireError(_("You cannot hire yourself."))
    if is_blocked_between(employer, candidate):
        raise HireError(_("Not allowed."))
    if int(hold_days) not in (30, 60, 90):
        raise HireError(_("Choose 30, 60 or 90 days."))
    if not 5000 <= int(monthly_salary) <= 5000000:
        raise HireError(_("Enter a monthly salary between 5,000 and 5,000,000."))
    if ResultHire.objects.filter(employer=employer, candidate=candidate, status__in=("offered", "held", "left_reported", "disputed")).exists():
        raise HireError(_("You already have an open Pay-per-Result hire with this person."))
    fee = (Decimal(monthly_salary) * result_fee_percent() / 100).quantize(CENT, ROUND_HALF_UP)
    r = ResultHire.objects.create(employer=employer, candidate=candidate, job=job, position=position[:140], monthly_salary=monthly_salary, hold_days=hold_days, fee=fee)
    notify(candidate, employer, "result_offer", link=_rlink(r), note=position[:60])
    return r


def _rget(pk):
    return ResultHire.objects.select_related("employer", "candidate").get(pk=pk)


@transaction.atomic
def result_accept(r, candidate):
    """The candidate confirms they joined. The employer's fee is locked in escrow at this moment."""
    r = _rget(r.pk)
    if r.candidate_id != candidate.id or r.status != "offered":
        raise HireError(_("Not allowed."))
    try:
        wallet._debit(r.employer, r.fee)
    except WalletError:
        raise HireError(_("The employer's wallet balance is too low right now. Ask them to add funds, then confirm again."))
    wallet._tx(r.employer, "escrow_fund", -r.fee, note=("Pay-per-Result: %s" % r.position)[:80])
    r.status, r.started = "held", timezone.now()
    r.save(update_fields=["status", "started"])
    notify(r.employer, candidate, "result_started", link=_rlink(r), note=r.position[:60])


@transaction.atomic
def result_decline(r, candidate):
    r = _rget(r.pk)
    if r.candidate_id != candidate.id or r.status != "offered":
        raise HireError(_("Not allowed."))
    r.status = "declined"
    r.save(update_fields=["status"])
    notify(r.employer, candidate, "result_declined", link=_rlink(r), note=r.position[:60])


def _result_refund(r, actor):
    wallet._credit(r.employer, r.fee)
    wallet._tx(r.employer, "escrow_refund", r.fee, note=("Pay-per-Result refund: %s" % r.position)[:80])
    r.status = "refunded"
    r.save(update_fields=["status"])
    notify(r.employer, actor, "result_refunded", link=_rlink(r), note=r.position[:60])


def _result_release(r, actor):
    # ProNet's success fee: the employer's escrowed money is simply consumed; the fee is recorded on a zero-amount ledger line.
    wallet._tx(r.employer, "result_fee", 0, fee=r.fee, note=("Pay-per-Result success fee: %s" % r.position)[:80])
    r.status = "released"
    r.save(update_fields=["status"])
    notify(r.employer, actor, "result_released", link=_rlink(r), note=r.position[:60])
    notify(r.candidate, actor, "result_released", link=_rlink(r), note=r.position[:60])


@transaction.atomic
def result_left_by_candidate(r, candidate):
    r = _rget(r.pk)
    if r.candidate_id != candidate.id or r.status not in ("held", "left_reported"):
        raise HireError(_("Not allowed."))
    _result_refund(r, candidate)


@transaction.atomic
def result_report_left(r, employer, note=""):
    r = _rget(r.pk)
    if r.employer_id != employer.id or r.status != "held":
        raise HireError(_("Not allowed."))
    r.status, r.report_at, r.note = "left_reported", timezone.now(), (note or "")[:500]
    r.save(update_fields=["status", "report_at", "note"])
    notify(r.candidate, employer, "result_left", link=_rlink(r), note=r.position[:60])


@transaction.atomic
def result_contest(r, candidate, reason):
    r = _rget(r.pk)
    if r.candidate_id != candidate.id or r.status != "left_reported":
        raise HireError(_("Not allowed."))
    if not (reason or "").strip():
        raise HireError(_("Please explain why you are still working there."))
    r.status, r.note = "disputed", reason.strip()[:500]
    r.save(update_fields=["status", "note"])
    notify(r.employer, candidate, "result_disputed", link=_rlink(r), note=r.position[:60])


@transaction.atomic
def result_resolve(r, staff_user, success):
    r = _rget(r.pk)
    if r.status != "disputed":
        raise HireError(_("Not in dispute."))
    _result_release(r, staff_user) if success else _result_refund(r, staff_user)


def settle_results(now=None):
    """Daily job: held hires that survived `hold_days` become a paid success fee; unanswered 'left' reports are refunded."""
    now = now or timezone.now()
    n = 0
    for r in ResultHire.objects.filter(status="held", started__isnull=False):
        if r.due <= now:
            with transaction.atomic():
                r = _rget(r.pk)
                if r.status == "held":
                    _result_release(r, r.employer)
                    n += 1
    for r in ResultHire.objects.filter(status="left_reported", report_at__lte=now - timedelta(days=RESULT_REPORT_GRACE_DAYS)):
        with transaction.atomic():
            r = _rget(r.pk)
            if r.status == "left_reported":
                _result_refund(r, r.candidate)
                n += 1
    return n
