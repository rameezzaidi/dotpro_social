from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from core.utils import safe_next
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from creator import services as wallet
from moderation.services import is_blocked_between, users_for

from . import services
from . import matching
from .forms import FreelanceForm, GigForm, ProposalForm, TalentForm
from .models import Contract, FreelanceProfile, Gig, Milestone, Proposal, ResultHire, TalentProfile, TalentUnlock

User = get_user_model()


def _guard(request, fn, *args, ok=None):
    try:
        fn(*args)
        if ok:
            messages.success(request, ok)
        return True
    except services.HireError as e:
        messages.error(request, str(e))
        return False


# ------------------------------------------------------------------ gigs
@login_required
def gigs(request):
    q = (request.GET.get("q") or "").strip()
    qs = Gig.objects.filter(status="open").select_related("client").exclude(client__restriction__in=("suspend", "ban"))
    mine, theirs = [], []
    from moderation.models import UserBlock

    blocked = UserBlock.objects.filter(Q(blocker=request.user) | Q(blocked=request.user))
    ids = set(blocked.values_list("blocker_id", flat=True)) | set(blocked.values_list("blocked_id", flat=True))
    qs = qs.exclude(client_id__in=ids - {request.user.id})
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(skills__icontains=q) | Q(description__icontains=q))
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(request, "hire/gigs.html", {"page": page, "q": q, "held": services.escrow_held(request.user)})


@login_required
def gig_new(request):
    f = GigForm(request.POST or None)
    if request.method == "POST" and f.is_valid():
        if request.user.restriction:
            messages.error(request, _("Your account is restricted right now."))
        else:
            g = f.save(commit=False)
            g.client = request.user
            g.save()
            n = matching.notify_gig_matches(g)
            messages.success(request, _("Your gig is live. Proposals will appear here."))
            if n:
                messages.info(request, _("%(n)d freelancer(s) with matching skills were told about it.") % {"n": n})
            return redirect(g)
    return render(request, "hire/gig_form.html", {"form": f})


@login_required
def gig_detail(request, pk):
    g = get_object_or_404(Gig.objects.select_related("client"), pk=pk)
    me = request.user
    if is_blocked_between(me, g.client) and g.client_id != me.id:
        raise Http404
    mine = g.proposals.filter(freelancer=me).first()
    ctx = {"gig": g, "is_client": g.client_id == me.id, "mine": mine}
    if g.client_id == me.id:
        ctx["proposals"] = g.proposals.select_related("freelancer").exclude(status="withdrawn")
        if g.status == "open":
            invited = set(g.invites.values_list("freelancer_id", flat=True))
            ctx["suggested"] = [{"f": f, "pct": pct, "hit": hit, "invited": f.user_id in invited} for f, pct, hit in matching.matching_freelancers(g, 6)]
    elif g.status == "open":
        ctx["form"] = ProposalForm(instance=mine)
    c = getattr(g, "contract", None) if hasattr(g, "contract") else None
    ctx["contract"] = c if c and me.id in (c.client_id, c.freelancer_id) else None
    return render(request, "hire/gig_detail.html", ctx)


@login_required
@require_POST
def proposal_send(request, pk):
    g = get_object_or_404(Gig, pk=pk)
    f = ProposalForm(request.POST)
    if f.is_valid():
        _guard(request, services.submit_proposal, g, request.user, f.cleaned_data["cover"], f.cleaned_data["price"], f.cleaned_data["days"], ok=_("Proposal sent."))
    else:
        messages.error(request, _("Please check your proposal: ") + "; ".join(e for errs in f.errors.values() for e in errs))
    return redirect(g)


@login_required
@require_POST
def proposal_accept(request, pk):
    p = get_object_or_404(Proposal.objects.select_related("gig"), pk=pk)
    try:
        c = services.accept_proposal(p, request.user)
    except services.HireError as e:
        messages.error(request, str(e))
        return redirect(p.gig)
    messages.success(request, _("Proposal accepted. Fund the first milestone to start the work."))
    return redirect(c)


@login_required
@require_POST
def gig_close(request, pk):
    g = get_object_or_404(Gig, pk=pk, client=request.user, status="open")
    g.status = "closed"
    g.save(update_fields=["status"])
    g.proposals.filter(status="pending").update(status="rejected")
    messages.info(request, _("Gig closed."))
    return redirect("hire:mine")


# ------------------------------------------------------------------ contracts
@login_required
def mine(request):
    return render(request, "hire/mine.html", {
        "my_gigs": Gig.objects.filter(client=request.user).select_related("contract"),
        "contracts": services.contracts_for(request.user),
        "bids": Proposal.objects.filter(freelancer=request.user, status="pending").select_related("gig"),
        "wallet": wallet.wallet_for(request.user), "held": services.escrow_held(request.user),
        "suggested": [{"f": f, "pct": pct, "hit": hit, "gig": g, "invited": g.invites.filter(freelancer=f.user).exists()} for f, pct, hit, g in matching.suggestions_for_finder(request.user)],
        "fl": getattr(request.user, "freelance", None),
    })


def _contract(request, pk):
    c = get_object_or_404(Contract.objects.select_related("gig", "client", "freelancer"), pk=pk)
    if request.user.id not in (c.client_id, c.freelancer_id):
        raise Http404
    return c


@login_required
def contract_detail(request, pk):
    c = _contract(request, pk)
    from trust.services import pending_feedback

    can_review = any(k == "gig" and ref == c.pk for k, ref, _p, _c in pending_feedback(request.user))
    return render(request, "hire/contract.html", {
        "c": c, "ms": c.milestones.all(), "is_client": request.user.id == c.client_id, "other": c.other(request.user),
        "wallet": wallet.wallet_for(request.user), "can_review": can_review,
        "fee": c.fee_percent, "locked": c.milestones.exclude(status="pending").exists(),
    })


@login_required
@require_POST
def milestones_set(request, pk):
    c = _contract(request, pk)
    titles, amounts = request.POST.getlist("title"), request.POST.getlist("amount")
    rows = []
    try:
        for t, a in zip(titles, amounts):
            if t.strip() or a.strip():
                amt = Decimal(a or "0")
                if not amt.is_finite() or abs(amt) > Decimal("100000000"):
                    raise InvalidOperation
                rows.append((t, amt))
    except InvalidOperation:
        messages.error(request, _("Enter valid amounts."))
        return redirect(c)
    _guard(request, services.set_milestones, c, request.user, rows, ok=_("Milestones saved."))
    return redirect(c)


def _ms_action(request, pk, fn, ok, *extra):
    m = get_object_or_404(Milestone.objects.select_related("contract"), pk=pk)
    c = _contract(request, m.contract_id)
    _guard(request, fn, m, request.user, *extra, ok=ok)
    return redirect(c)


@login_required
@require_POST
def ms_fund(request, pk):
    return _ms_action(request, pk, services.fund, _("Money is now held safely in escrow."))


@login_required
@require_POST
def ms_submit(request, pk):
    return _ms_action(request, pk, services.submit_work, _("Work submitted. The client can now release payment."), request.POST.get("note", ""))


@login_required
@require_POST
def ms_release(request, pk):
    return _ms_action(request, pk, services.release, _("Payment released."))


@login_required
@require_POST
def ms_revision(request, pk):
    return _ms_action(request, pk, services.request_revision, _("Revision requested."), request.POST.get("note", ""))


@login_required
@require_POST
def ms_refund(request, pk):
    return _ms_action(request, pk, services.refund_by_freelancer, _("The client was refunded."))


@login_required
@require_POST
def ms_dispute(request, pk):
    return _ms_action(request, pk, services.dispute, _("Dispute opened. A ProNet moderator will review it."), request.POST.get("reason", ""))


# ------------------------------------------------------------------ verified talent
@login_required
def talent(request):
    from proof.models import Assessment

    skill = (request.GET.get("skill") or "").strip()
    min_score = request.GET.get("min") or ""
    city = (request.GET.get("city") or "").strip()
    avail = request.GET.get("avail") or ""
    qs = services.verified_talent(request.user)
    if skill:
        qs = qs.filter(attempts__passed=True, attempts__assessment__skill_name__iexact=skill)
        if min_score.isdigit():
            qs = qs.filter(attempts__passed=True, attempts__assessment__skill_name__iexact=skill, attempts__score__gte=int(min_score))
    elif min_score.isdigit():
        qs = qs.filter(attempts__passed=True, attempts__score__gte=int(min_score))
    if city:
        qs = qs.filter(location__icontains=city)
    if avail in ("fulltime", "contract"):
        qs = qs.filter(talent__availability__in=(avail, "any"))
    qs = qs.distinct().order_by("-id")
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    users = list(page.object_list)
    tests = services.passed_tests(users)
    unlocked = set(TalentUnlock.objects.filter(employer=request.user, candidate__in=users).values_list("candidate_id", flat=True))
    rows = [{"u": u, "tests": tests.get(u.id, []), "unlocked": u.id in unlocked} for u in users]
    return render(request, "hire/talent.html", {
        "rows": rows, "page": page, "skill": skill, "min": min_score, "city": city, "avail": avail,
        "skills": Assessment.objects.filter(is_active=True).order_by("skill_name").values_list("skill_name", flat=True).distinct(),
        "price": services.unlock_price(), "wallet": wallet.wallet_for(request.user),
    })


@login_required
@require_POST
def talent_unlock(request, user_id):
    cand = get_object_or_404(users_for(User.objects.all(), request.user), pk=user_id)
    try:
        if services.unlock_talent(request.user, cand):
            messages.success(request, _("Contact details unlocked."))
    except services.HireError as e:
        messages.error(request, str(e))
    return redirect("hire:talent_contact", user_id=cand.pk)


@login_required
def talent_contact(request, user_id):
    cand = get_object_or_404(User, pk=user_id)
    u = get_object_or_404(TalentUnlock, employer=request.user, candidate=cand)
    tp = getattr(cand, "talent", None)
    if not tp or not tp.listed:
        raise Http404
    return render(request, "hire/talent_contact.html", {"cand": cand, "tests": services.passed_tests([cand]).get(cand.id, []), "unlock": u, "tp": tp})


@login_required
def talent_me(request):
    tp, _created = TalentProfile.objects.get_or_create(user=request.user)
    f = TalentForm(request.POST or None, instance=tp)
    from proof.models import Attempt

    passed = Attempt.objects.filter(user=request.user, passed=True).exists()
    if request.method == "POST" and f.is_valid():
        t = f.save(commit=False)
        if t.listed and not passed:
            t.listed = False
            messages.warning(request, _("Pass at least one skill test first, then you can be listed."))
        else:
            messages.success(request, _("Saved."))
        t.save()
        return redirect("hire:talent_me")
    unlocks = TalentUnlock.objects.filter(candidate=request.user).count()
    return render(request, "hire/talent_me.html", {"form": f, "passed": passed, "unlocks": unlocks})


# ------------------------------------------------------------------ freelancer status, project hunt, suggestions
@login_required
def freelance_me(request):
    fl = getattr(request.user, "freelance", None)
    was = bool(fl and fl.available)
    f = FreelanceForm(request.POST or None, instance=fl)
    if request.method == "POST" and f.is_valid():
        o = f.save(commit=False)
        o.user = request.user
        o.save()
        if o.available and not was:
            matching.notify_finders(o)
        messages.success(request, _("You are now shown as an active freelancer.") if o.available else _("Your freelance status is saved (not available)."))
        return redirect("hire:hunt" if o.available else request.user.get_absolute_url())
    return render(request, "hire/freelance_me.html", {"form": f, "fl": fl, "skill_count": request.user.skills.count()})


@login_required
@require_POST
def freelance_toggle(request):
    fl, created = FreelanceProfile.objects.get_or_create(user=request.user, defaults={"available": False})
    fl.available = not fl.available
    fl.save()
    if fl.available:
        matching.notify_finders(fl)
        messages.success(request, _("You are now shown as an active freelancer."))
    else:
        messages.info(request, _("You are shown as busy."))
    return redirect(safe_next(request, request.user.get_absolute_url()))


@login_required
def hunt(request):
    """Freelancer's project hunt: open gigs ranked by how well they fit my skills."""
    q = (request.GET.get("q") or "").strip()
    matches = matching.matching_gigs(request.user, 20)
    others = None
    if q:
        others = Gig.objects.filter(status="open").exclude(client=request.user).exclude(client__restriction__in=("suspend", "ban")).filter(
            Q(title__icontains=q) | Q(skills__icontains=q) | Q(description__icontains=q)).select_related("client")[:30]
        others = [g for g in others if not is_blocked_between(request.user, g.client)]
    return render(request, "hire/hunt.html", {
        "matches": matches, "q": q, "others": others, "fl": getattr(request.user, "freelance", None),
        "skill_count": request.user.skills.count(), "tab": "hunt",
    })


@login_required
def freelancers(request):
    q = (request.GET.get("q") or "").strip()
    qs = matching.available_freelancers(exclude=request.user)
    from moderation.models import UserBlock

    b = UserBlock.objects.filter(Q(blocker=request.user) | Q(blocked=request.user))
    qs = qs.exclude(user_id__in=set(b.values_list("blocker_id", flat=True)) | set(b.values_list("blocked_id", flat=True)))
    if q:
        qs = qs.filter(Q(headline__icontains=q) | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q) | Q(user__skills__name__icontains=q) | Q(user__headline__icontains=q)).distinct()
    page = Paginator(qs.order_by("-updated"), 12).get_page(request.GET.get("page"))
    from accounts.models import Skill
    from trust.services import reputation

    ids = [f.user_id for f in page.object_list]
    sk = {}
    for uid, name in Skill.objects.filter(user_id__in=ids).values_list("user_id", "name"):
        sk.setdefault(uid, []).append(name)
    rows = [{"f": f, "skills": sk.get(f.user_id, [])[:6], "rep": reputation(f.user)} for f in page.object_list]
    my_gigs = list(Gig.objects.filter(client=request.user, status="open")[:10])
    return render(request, "hire/freelancers.html", {"rows": rows, "page": page, "q": q, "my_gigs": my_gigs, "tab": "freelancers"})


@login_required
@require_POST
def invite(request, pk, user_id):
    g = get_object_or_404(Gig, pk=pk, client=request.user, status="open")
    fl = get_object_or_404(FreelanceProfile, user_id=user_id, available=True)
    if is_blocked_between(request.user, fl.user) or fl.user.restriction in ("suspend", "ban") or fl.user_id == request.user.id:
        raise Http404
    if matching.invite(g, fl.user):
        messages.success(request, _("Invitation sent to %(n)s.") % {"n": fl.user.full_name})
    else:
        messages.info(request, _("You already invited %(n)s to this gig.") % {"n": fl.user.full_name})
    return redirect(safe_next(request, g))


# ------------------------------------------------------------------ Pay-per-Result Hiring
@login_required
def results(request):
    services.settle_results()
    mine = ResultHire.objects.filter(Q(employer=request.user) | Q(candidate=request.user)).select_related("employer", "candidate")
    return render(request, "hire/results.html", {"rows": mine, "tab": "results", "pct": services.result_fee_percent()})


@login_required
def result_new(request, app_id):
    from careers.models import Application

    app = get_object_or_404(Application.objects.select_related("job", "applicant"), pk=app_id, job__poster=request.user)
    if request.method == "POST":
        try:
            r = services.result_offer(request.user, app.applicant, app.job, request.POST.get("position") or app.job.title, int(request.POST.get("salary") or 0), int(request.POST.get("hold") or 0))
            messages.success(request, _("Offer sent. The success fee is only charged after the candidate confirms they joined and stays %(d)s days.") % {"d": r.hold_days})
            return redirect(r)
        except (services.HireError, ValueError) as e:
            messages.error(request, str(e) or _("Check the amounts."))
    return render(request, "hire/result_new.html", {"app": app, "pct": services.result_fee_percent(), "tab": "results", "default_salary": app.proposed_rate or app.job.budget_min or ""})


@login_required
def result_detail(request, pk):
    services.settle_results()
    r = get_object_or_404(ResultHire.objects.select_related("employer", "candidate", "job"), pk=pk)
    if request.user.id not in (r.employer_id, r.candidate_id):
        raise Http404
    return render(request, "hire/result_detail.html", {"r": r, "is_employer": r.employer_id == request.user.id, "tab": "results"})


@login_required
@require_POST
def result_action(request, pk, action):
    r = get_object_or_404(ResultHire, pk=pk)
    if request.user.id not in (r.employer_id, r.candidate_id):
        raise Http404
    u = request.user
    table = {
        "accept": (services.result_accept, (r, u), _("Confirmed. The employer's success fee is now held in escrow.")),
        "decline": (services.result_decline, (r, u), _("Offer declined.")),
        "left": (services.result_left_by_candidate, (r, u), _("Noted. The employer was refunded.")),
        "report": (services.result_report_left, (r, u, request.POST.get("note", "")), _("Reported. The candidate has 3 days to respond.")),
        "contest": (services.result_contest, (r, u, request.POST.get("reason", "")), _("Dispute opened. ProNet staff will review it.")),
    }
    if action not in table:
        raise Http404
    fn, args, ok = table[action]
    _guard(request, fn, *args, ok=ok)
    return redirect(r)
