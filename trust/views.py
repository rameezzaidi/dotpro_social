from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.models import Experience, User

from . import services as svc
from .models import ExperienceConfirmation


@login_required
def home(request):
    rep = svc.reputation(request.user)
    return render(request, "trust/home.html", {
        "rep": rep, "pending_requests": ExperienceConfirmation.objects.filter(colleague=request.user, status="pending").count(),
        "pending_feedback": len(svc.pending_feedback(request.user)), "experiences": svc.annotate_experiences(request.user.experiences.all()),
    })


@login_required
def score(request, slug):
    person = get_object_or_404(User, slug=slug, is_active=True)
    from moderation.services import is_blocked_between

    if person.id != request.user.id and is_blocked_between(request.user, person) and not request.user.is_staff:
        raise Http404
    return render(request, "trust/score.html", {"person": person, "rep": svc.reputation(person), "feedback": svc.feedback_summary(person), "reviews": svc.visible_reviews(person)[:20], "is_me": person.id == request.user.id})


@login_required
def experience(request, pk):
    exp = get_object_or_404(Experience, pk=pk, user=request.user)
    if request.method == "POST":
        ids = [int(i) for i in request.POST.getlist("colleague") if i.isdigit()]
        chosen = [u for u in svc.eligible_colleagues(exp) if u.id in ids]
        if not chosen:
            messages.error(request, _("Choose at least one colleague."))
        else:
            made = svc.request_confirmation(exp, chosen, request.POST.get("project", ""))
            messages.success(request, _("Asked %(n)s colleague(s) to confirm.") % {"n": len(chosen)}) if made else messages.info(request, _("They were already asked."))
            return redirect("trust:experience", pk=exp.pk)
    asked = {c.colleague_id: c for c in exp.confirmations.filter(kind="employment")}
    colleagues = svc.eligible_colleagues(exp)
    for u in colleagues:
        u.ask = asked.get(u.id)
    st = svc.experience_status(exp)
    return render(request, "trust/experience.html", {"exp": exp, "colleagues": colleagues, "st": st, "need": __import__("django.conf", fromlist=["settings"]).settings.TRUST_MIN_CONFIRMATIONS,
                                                       "confirmations": exp.confirmations.select_related("colleague")})


@login_required
def requests_inbox(request):
    rows = ExperienceConfirmation.objects.filter(colleague=request.user).select_related("experience__user").order_by("-created")
    pending = [r for r in rows if r.status == "pending"]
    done = [r for r in rows if r.status != "pending"][:20]
    return render(request, "trust/requests.html", {"pending": pending, "done": done})


@login_required
@require_POST
def decide_request(request, pk):
    conf = get_object_or_404(ExperienceConfirmation.objects.select_related("experience__user"), pk=pk, colleague=request.user)
    confirm = request.POST.get("action") == "confirm"
    if svc.decide(conf, request.user, confirm, request.POST.get("note", "")):
        messages.success(request, _("Thank you. Confirmed.") if confirm else _("Request declined. They are not told why."))
    else:
        messages.error(request, _("We could not verify that you worked there at the same time."))
    return redirect("trust:requests")


@login_required
def feedback_list(request):
    return render(request, "trust/feedback.html", {"items": svc.pending_feedback(request.user)})


@login_required
def review_form(request, kind, ref_id, subject_id):
    subject = get_object_or_404(User, pk=subject_id, is_active=True)
    person, ctx = svc.find_engagement(request.user, kind, ref_id, subject.id)
    if not person:
        messages.error(request, _("You can only give feedback after working together."))
        return redirect("trust:feedback")
    if request.method == "POST":
        try:
            rating = int(request.POST.get("rating", 0))
        except ValueError:
            rating = 0
        r, err = svc.leave_review(request.user, kind, ref_id, subject, rating, request.POST.get("text", ""))
        if err:
            messages.error(request, err)
        else:
            messages.success(request, _("Thank you for your feedback."))
            return redirect("trust:feedback")
    return render(request, "trust/review_form.html", {"subject": subject, "context": ctx})


# ------------------------------------------------------------------ Skill Passport + Gap Coach
def passport(request, slug):
    from .models import PassportSetting

    person = get_object_or_404(User, slug=slug, is_active=True)
    is_me = request.user.is_authenticated and request.user.id == person.id
    setting = PassportSetting.objects.filter(user=person).first()
    if person.restriction in ("suspend", "ban") and not (request.user.is_authenticated and request.user.is_staff):
        raise Http404
    if not is_me and not (setting and setting.public):
        raise Http404
    if request.user.is_authenticated and not is_me:
        from moderation.services import is_blocked_between

        if is_blocked_between(request.user, person):
            raise Http404
    ctx = svc.passport_data(person, show_gigs=setting.show_gigs if setting else True)
    ctx.update({"person": person, "is_me": is_me, "setting": setting, "public_url": request.build_absolute_uri(request.path)})
    return render(request, "trust/passport.html", ctx)


@login_required
@require_POST
def passport_settings(request):
    from .models import PassportSetting

    s, _c = PassportSetting.objects.get_or_create(user=request.user)
    s.public = bool(request.POST.get("public"))
    s.show_gigs = bool(request.POST.get("show_gigs"))
    s.save()
    messages.success(request, _("Passport settings saved."))
    return redirect("trust:passport", slug=request.user.slug)


@login_required
def gap(request, job_id):
    """Skill-to-Job Gap Coach: what is missing for this job, and the fastest way to close each gap."""
    from careers.models import Job
    from careers.services import match_score
    from proof.models import Assessment
    from proof.services import verified_names

    job = get_object_or_404(Job, pk=job_id)
    pct, matched, missing = match_score(request.user, job.skills)
    verified = verified_names(request.user)
    tests = list(Assessment.objects.filter(is_active=True))
    by_skill = {}
    for a in tests:
        by_skill.setdefault(a.skill_name.lower(), a)

    from mentor.models import MentorProfile
    from creator.models import Product

    steps = []
    for sk in missing:
        t = by_skill.get(sk.lower())
        mentors = [m for m in MentorProfile.objects.filter(active=True, topics__icontains=sk).exclude(user=request.user).select_related("user")[:3]]
        prods = list(Product.objects.filter(is_active=True).filter(title__icontains=sk)[:2])
        steps.append({"skill": sk, "test": t, "mentors": mentors, "products": prods})
    to_verify = [{"skill": sk, "test": by_skill.get(sk.lower())} for sk in matched if sk.lower() not in verified]
    ready = {"pct": pct if pct is not None else 100, "verified": sum(1 for sk in matched if sk.lower() in verified), "matched": len(matched), "total": len(matched) + len(missing)}
    return render(request, "trust/gap.html", {"job": job, "steps": steps, "to_verify": to_verify, "ready": ready, "matched": matched})
