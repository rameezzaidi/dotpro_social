from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.models import Skill
from network.services import connected_ids
from notifications.services import notify

from .forms import CertificationForm, ChallengeForm, ProjectForm, SubmissionForm
from . import uploads
from .models import Assessment, Attempt, Certification, Challenge, Endorsement, Project, ProjectImage, Submission, TestSession
from .services import badges

ITEMS = {"project": (Project, ProjectForm, "Project"), "certification": (Certification, CertificationForm, "Certification")}
COOLDOWN = timedelta(hours=24)


@login_required
def item_form(request, kind, pk=None):
    if kind not in ITEMS:
        raise Http404
    model, form_class, label = ITEMS[kind]
    obj = get_object_or_404(model, pk=pk, user=request.user) if pk else None
    form = form_class(request.POST or None, request.FILES or None, instance=obj)
    gallery_errors = []
    if request.method == "POST" and form.is_valid():
        files = request.FILES.getlist("gallery") if kind == "project" else []
        room = uploads.MAX_GALLERY - (obj.images.count() if obj else 0)
        if len(files) > max(room, 0):
            gallery_errors.append(_("You can have up to %(n)d screenshots per project.") % {"n": uploads.MAX_GALLERY})
        for f in files:
            e = uploads.check(f)
            if e:
                gallery_errors.append(e)
        if not gallery_errors:
            o = form.save(commit=False)
            o.user = request.user
            o.save()
            for f in files:
                ProjectImage.objects.create(project=o, image=f)
            messages.success(request, _("Saved."))
            return redirect(o.get_absolute_url())
    return render(request, "proof/item_form.html", {
        "form": form, "title": (_("Edit") if obj else _("Add")) + " " + _(label), "kind": kind, "obj": obj,
        "gallery_errors": gallery_errors, "max_gallery": uploads.MAX_GALLERY,
    })


def _viewable(request, owner):
    """Same visibility rules as the profile: blocks, restrictions and 'connections only'."""
    if owner.id == request.user.id or request.user.is_staff:
        return
    from moderation import services as mod
    from network.services import connected_ids

    if mod.is_blocked_between(request.user, owner) or owner.restriction in ("suspend", "ban"):
        raise Http404
    if owner.profile_visibility == "connections" and owner.id not in connected_ids(request.user):
        raise Http404


@login_required
def project_detail(request, pk):
    p = get_object_or_404(Project.objects.select_related("user"), pk=pk)
    _viewable(request, p.user)
    others = p.user.projects.exclude(pk=p.pk)[:3]
    return render(request, "proof/project_detail.html", {"p": p, "images": p.images.all(), "is_me": p.user_id == request.user.id, "others": others})


@login_required
def certificate_detail(request, pk):
    c = get_object_or_404(Certification.objects.select_related("user"), pk=pk)
    _viewable(request, c.user)
    return render(request, "proof/certificate_detail.html", {"c": c, "is_me": c.user_id == request.user.id})


@login_required
@require_POST
def project_image_delete(request, pk, image_id):
    img = get_object_or_404(ProjectImage, pk=image_id, project_id=pk, project__user=request.user)
    img.image.delete(save=False)
    img.delete()
    return redirect("proof:item_edit", "project", pk)


@login_required
@require_POST
def item_delete(request, kind, pk):
    if kind not in ITEMS:
        raise Http404
    get_object_or_404(ITEMS[kind][0], pk=pk, user=request.user).delete()
    return redirect(request.user.get_absolute_url())


@login_required
@require_POST
def endorse(request, skill_id):
    skill = get_object_or_404(Skill.objects.select_related("user"), pk=skill_id)
    if skill.user_id == request.user.id or skill.user_id not in connected_ids(request.user):
        messages.error(request, _("You can only endorse skills of your connections."))
    else:
        obj, created = Endorsement.objects.get_or_create(skill=skill, endorser=request.user)
        if created:
            notify(skill.user, request.user, "endorsement", link=skill.user.get_absolute_url())
        else:
            obj.delete()
    return redirect(skill.user.get_absolute_url())


# ---------------- Skill tests ----------------
@login_required
def assessments(request):
    best = {}
    for at in Attempt.objects.filter(user=request.user):
        cur = best.get(at.assessment_id)
        if not cur or at.score > cur.score:
            best[at.assessment_id] = at
    items = list(Assessment.objects.filter(is_active=True))
    for a in items:
        a.best = best.get(a.id)
        a.q_count = a.questions.count()
    return render(request, "proof/assessments.html", {"items": items, "badges": badges(request.user)})


@login_required
def take(request, slug):
    """Live skill test: the clock runs on the server, questions are a random subset, options are shuffled
    per session and leaving the tab is counted (MAX_SWITCHES = automatic fail)."""
    import random

    from django.conf import settings

    a = get_object_or_404(Assessment, slug=slug, is_active=True)
    last_fail = Attempt.objects.filter(user=request.user, assessment=a, passed=False).first()
    if last_fail and timezone.now() - last_fail.taken < COOLDOWN:
        return render(request, "proof/cooldown.html", {"a": a, "retry": last_fail.taken + COOLDOWN})
    now = timezone.now()
    sess = TestSession.objects.filter(user=request.user, assessment=a, finished=False).first()
    if sess and request.method == "GET" and sess.deadline + timedelta(seconds=45) < now:
        sess.finished = True
        sess.save(update_fields=["finished"])
        sess = None
    if request.method == "POST":
        if not sess or str(sess.pk) != request.POST.get("session"):
            return redirect("proof:take", slug=a.slug)
        by_id = {q.id: q for q in a.questions.all()}
        questions = [by_id[i] for i in sess.question_ids if i in by_id]
        try:
            switches = max(sess.switches, min(99, int(request.POST.get("switches", 0))))
        except ValueError:
            switches = sess.switches
        right, review = 0, []
        for q in questions:
            ans = request.POST.get(f"q{q.id}", "")
            ok = ans == q.correct
            right += ok
            review.append({"q": q, "ans": ans, "ok": ok})
        score = round(right * 100 / len(questions)) if questions else 0
        late = now > sess.deadline + timedelta(seconds=45)
        flagged = switches >= settings.TEST_MAX_SWITCHES
        passed = score >= a.pass_mark and not late and not flagged
        sess.finished, sess.switches = True, switches
        sess.save(update_fields=["finished", "switches"])
        Attempt.objects.create(user=request.user, assessment=a, score=score, passed=passed)
        reason = _("Time ran out before you submitted.") if late else _("You left the test tab too many times, so the attempt was ended.") if flagged else ""
        return render(request, "proof/result.html", {"a": a, "score": score, "passed": passed, "review": review, "right": right, "total": len(questions), "reason": reason})
    all_q = list(a.questions.all())
    if not all_q:
        messages.info(request, _("This test has no questions yet."))
        return redirect("proof:assessments")
    if not sess:
        picked = random.sample(all_q, min(len(all_q), settings.TEST_QUESTIONS))
        sess = TestSession.objects.create(
            user=request.user, assessment=a, question_ids=[q.id for q in picked], seed=random.randrange(1, 10**9),
            deadline=now + timedelta(minutes=a.minutes))
    by_id = {q.id: q for q in all_q}
    questions = [by_id[i] for i in sess.question_ids if i in by_id]
    for q in questions:
        opts = q.options()
        random.Random(sess.seed + q.id).shuffle(opts)
        q.shuffled = opts
    remaining = max(1, int((sess.deadline - now).total_seconds()))
    return render(request, "proof/take.html", {"a": a, "questions": questions, "session": sess, "remaining": remaining, "max_switches": settings.TEST_MAX_SWITCHES})


# ---------------- Challenges ----------------
@login_required
def challenges(request):
    mine = set(Submission.objects.filter(user=request.user).values_list("challenge_id", flat=True))
    items = Challenge.objects.select_related("creator")
    return render(request, "proof/challenges.html", {"items": items, "mine": mine})


@login_required
def challenge_form(request):
    form = ChallengeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        c = form.save(commit=False)
        c.creator = request.user
        c.save()
        messages.success(request, _("Challenge published."))
        return redirect(c)
    return render(request, "careers/form.html", {"form": form, "title": _("Create a challenge"), "back": "proof:challenges", "icon": "target"})


@login_required
def challenge_detail(request, pk):
    c = get_object_or_404(Challenge.objects.select_related("creator"), pk=pk)
    mine = c.creator_id == request.user.id
    sub = Submission.objects.filter(challenge=c, user=request.user).first()
    form = None
    if not mine and not sub and c.is_open:
        form = SubmissionForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            s = form.save(commit=False)
            s.challenge, s.user = c, request.user
            s.save()
            notify(c.creator, request.user, "challenge_review", link=c.get_absolute_url())
            messages.success(request, _("Submission sent for review."))
            return redirect(c)
    subs = c.submissions.select_related("user") if mine else []
    return render(request, "proof/challenge_detail.html", {"c": c, "mine": mine, "sub": sub, "form": form, "subs": subs})


@login_required
@require_POST
def review_submission(request, pk):
    s = get_object_or_404(Submission.objects.select_related("challenge"), pk=pk, challenge__creator=request.user)
    st = request.POST.get("status")
    if st in ("approved", "needs_work"):
        s.status, s.feedback = st, (request.POST.get("feedback") or "").strip()[:1500]
        s.save(update_fields=["status", "feedback"])
        notify(s.user, request.user, "challenge_review", link=s.challenge.get_absolute_url())
    return redirect(s.challenge)
