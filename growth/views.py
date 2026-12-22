from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from ai import provider
from careers.models import Job
from feed.models import Post
from feed.services import can_view_post

from . import services as svc
from .models import Boost, GapReport, InterviewAnswer, InterviewSession


@login_required
def home(request):
    return render(request, "growth/home.html", {
        "api": provider.api_enabled(), "boosts_left": svc.boosts_left(request.user), "boost_total": settings.BOOST_FREE_PER_MONTH,
        "gap": request.user.gap_reports.first(), "interview": request.user.interviews.filter(finished=True).first(),
    })


# ------------------------------------------------------------------ Smart connections
@login_required
def smart_connections(request):
    from network.models import Connection
    from network.services import attach_relations

    rows = svc.smart_people(request.user, 18)
    people = attach_relations(request.user, [r[0] for r in rows])
    for p, (_p, score, reasons) in zip(people, rows):
        p.smart_reasons, p.smart_score = reasons, round(score)
    return render(request, "growth/people.html", {"people": people, "has_skills": request.user.skills.exists()})


# ------------------------------------------------------------------ Career gap detector
@login_required
def gap_home(request):
    jobs = Job.objects.filter(is_open=True).order_by("-created")[:40]
    ctx = {"jobs": jobs, "reports": request.user.gap_reports.all()[:8], "api": provider.api_enabled(), "target": request.GET.get("role", "")}
    if request.method == "POST":
        target = request.POST.get("target", "").strip()[:160]
        job = Job.objects.filter(pk=request.POST.get("job") or 0, is_open=True).first()
        if job and not target:
            target = job.title
        today = request.user.gap_reports.filter(created__date=timezone.localdate()).count()
        if not target:
            ctx["error"] = _("Type the job you want, or choose a job from the list.")
        elif today >= settings.GAP_DAILY_REPORTS:
            ctx["error"] = _("Daily limit reached. Try again tomorrow.")
        else:
            res = svc.gap_analyze(request.user, target, job)
            if not res["required"]:
                ctx["error"] = _("We could not work out the skills for this role. Try a more common title (e.g. Python Developer, Data Analyst) or pick a job from the list.")
                ctx["target"] = target
            else:
                rep = GapReport.objects.create(
                    user=request.user, target=target, job=job, required=",".join(res["required"]), matched=",".join(res["matched"]),
                    missing=",".join(res["missing"]), percent=res["percent"], plan=res["plan"], used_api=res["used_api"])
                return redirect("growth:gap_detail", pk=rep.pk)
    return render(request, "growth/gap.html", ctx)


@login_required
def gap_detail(request, pk):
    rep = get_object_or_404(GapReport, pk=pk, user=request.user)
    return render(request, "growth/gap_detail.html", {"rep": rep, "links": svc.learning_links(rep.missing_list), "required": [s for s in rep.required.split(",") if s]})


# ------------------------------------------------------------------ Interview simulator
@login_required
def interview_home(request):
    ctx = {"sessions": request.user.interviews.all()[:8], "jobs": Job.objects.filter(is_open=True).order_by("-created")[:40], "api": provider.api_enabled()}
    if request.method == "POST":
        role = request.POST.get("role", "").strip()[:160]
        job = Job.objects.filter(pk=request.POST.get("job") or 0, is_open=True).first()
        role = role or (job.title if job else "")
        if not role:
            ctx["error"] = _("Type the role you are interviewing for, or choose a job.")
        elif request.user.interviews.filter(created__date=timezone.localdate()).count() >= settings.INTERVIEW_DAILY_SESSIONS:
            ctx["error"] = _("Daily limit reached. Try again tomorrow.")
        else:
            qs, used = svc.make_questions(request.user, role, job)
            s = InterviewSession.objects.create(user=request.user, role=role, job=job, total=len(qs), used_api=used)
            InterviewAnswer.objects.bulk_create([InterviewAnswer(session=s, order=i + 1, question=q, category=c) for i, (q, c) in enumerate(qs)])
            return redirect("growth:interview_step", pk=s.pk)
    return render(request, "growth/interview.html", ctx)


def _skills_for(s):
    return (list(s.job.skill_list) if s.job else []) or svc.required_for(s.role) or sorted(svc.user_skill_names(s.user))


@login_required
def interview_step(request, pk):
    s = get_object_or_404(InterviewSession, pk=pk, user=request.user)
    if s.finished:
        return redirect("growth:interview_result", pk=s.pk)
    cur = s.answers.filter(answered=False).first()
    if not cur:
        svc.finish_session(s)
        return redirect("growth:interview_result", pk=s.pk)
    ctx = {"s": s, "cur": cur, "done": s.answers.filter(answered=True).count()}
    if request.method == "POST":
        text = request.POST.get("answer", "").strip()[:3000]
        if request.POST.get("skip"):
            text = ""
        if request.POST.get("skip") or text:
            c, t, p, fb, used = (0, 0, 0, _("Skipped."), False) if not text else svc.evaluate_answer(request.user, s.role, cur.question, cur.category, text, _skills_for(s))
            cur.answer, cur.answered, cur.communication, cur.technical, cur.problem_solving, cur.feedback = text, True, c, t, p, fb
            cur.save()
            if not s.answers.filter(answered=False).exists():
                svc.finish_session(s)
                return redirect("growth:interview_result", pk=s.pk)
            return redirect("growth:interview_step", pk=s.pk)
        ctx["error"] = _("Write your answer first, or press Skip.")
    return render(request, "growth/interview_step.html", ctx)


@login_required
def interview_result(request, pk):
    s = get_object_or_404(InterviewSession, pk=pk, user=request.user)
    if not s.finished:
        if s.answers.filter(answered=True).exists() and not s.answers.filter(answered=False).exists():
            svc.finish_session(s)
        else:
            return redirect("growth:interview_step", pk=s.pk)
    scores = [(_("Communication"), s.communication), (_("Technical answers"), s.technical), (_("Problem solving"), s.problem_solving)]
    return render(request, "growth/interview_result.html", {"s": s, "answers": s.answers.all(), "scores": scores})


# ------------------------------------------------------------------ GitHub import
@login_required
def github_import(request):
    ctx = {"q": request.POST.get("q", "") or request.GET.get("q", "")}
    if request.method == "GET" and ctx["q"]:
        request.method = "POST"          # a ?q= link from the GitHub account page looks the profile up straight away
        request.POST = request.GET
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "import":
            names = request.POST.getlist("repo")
            made = svc.import_repos(request.user, names)
            messages.success(request, _("%(n)s project(s) added to your portfolio.") % {"n": made}) if made else messages.info(request, _("Nothing new to import."))
            return redirect(reverse("accounts:profile", args=[request.user.slug]))
        try:
            owner, repo = svc.parse_github(ctx["q"])
            if repo:
                ctx["repos"] = [svc.get_repo(owner, repo)]
            else:
                ctx["repos"] = svc.list_repos(owner)
            ctx["owner"] = owner
            if not ctx["repos"]:
                ctx["error"] = _("No public repositories found.")
        except svc.GithubError as e:
            ctx["error"] = str(e)
    return render(request, "growth/github.html", ctx)


# ------------------------------------------------------------------ Free boost
@login_required
@require_POST
def boost_post(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    if not can_view_post(request.user, post):
        return redirect("feed:home")
    b, err = svc.start_boost(request.user, post)
    if err:
        messages.error(request, err)
    else:
        messages.success(request, _("Post boosted for %(h)s hours. You have %(n)s free boosts left this month.") % {"h": settings.BOOST_HOURS, "n": svc.boosts_left(request.user)})
    nxt = request.POST.get("next") or ""
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else post.get_absolute_url())


@login_required
def boosts(request):
    rows = []
    for b in Boost.objects.filter(user=request.user).select_related("post")[:30]:
        b.stats = svc.boost_stats(b)
        rows.append(b)
    return render(request, "growth/boosts.html", {"rows": rows, "left": svc.boosts_left(request.user), "total": settings.BOOST_FREE_PER_MONTH, "hours": settings.BOOST_HOURS})


# ------------------------------------------------------------------ Invite on WhatsApp
@login_required
def invite(request):
    link = request.build_absolute_uri(reverse("accounts:register"))
    text = _("I'm on ProNet, a professional network for skills, jobs and projects. Join me: %(l)s") % {"l": link}
    return render(request, "growth/invite.html", {"text": text, "wa": svc.wa_share_link(text), "link": link})


# ------------------------------------------------------------------ GitHub account link
@login_required
def github_account(request):
    acc = getattr(request.user, "github", None)
    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "start":
                acc = svc.start_code_link(request.user, request.POST.get("q", ""))
            elif action == "verify" and acc:
                svc.verify_code_link(acc)
                messages.success(request, _("GitHub account verified and linked."))
                return redirect("growth:github_account")
            elif action == "refresh" and acc:
                svc.refresh_github(acc)
                messages.success(request, _("GitHub data refreshed."))
                return redirect("growth:github_account")
            elif action == "disconnect" and acc:
                acc.delete()
                messages.success(request, _("GitHub account disconnected."))
                return redirect("growth:github_account")
        except svc.GithubError as e:
            error = str(e)
        acc = getattr(request.user.__class__.objects.get(pk=request.user.pk), "github", None)
    return render(request, "growth/github_account.html", {"acc": acc, "error": error, "oauth": svc.gh_oauth_enabled()})


@login_required
def github_oauth_start(request):
    import secrets

    if not svc.gh_oauth_enabled():
        return redirect("growth:github_account")
    state = secrets.token_urlsafe(24)
    request.session["gh_state"] = state
    from urllib.parse import urlencode

    cb = request.build_absolute_uri(reverse("growth:github_oauth_callback"))
    return redirect("https://github.com/login/oauth/authorize?" + urlencode({"client_id": __import__("os").environ["GITHUB_CLIENT_ID"], "redirect_uri": cb, "state": state, "scope": ""}))


@login_required
def github_oauth_callback(request):
    state = request.session.pop("gh_state", "")
    if not svc.gh_oauth_enabled() or not state or state != request.GET.get("state") or not request.GET.get("code"):
        messages.error(request, _("GitHub sign-in was not completed."))
        return redirect("growth:github_account")
    try:
        d = svc.oauth_exchange(request.GET["code"], request.build_absolute_uri(reverse("growth:github_oauth_callback")))
        svc.link_from_oauth(request.user, d)
        messages.success(request, _("GitHub account verified and linked."))
    except svc.GithubError as e:
        messages.error(request, str(e))
    return redirect("growth:github_account")
