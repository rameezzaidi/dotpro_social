from django.http import Http404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from core.utils import safe_next
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from notifications.services import notify

from .forms import ApplicationForm, CompanyForm, InterviewForm, JobForm, ServiceForm, ServiceRequestForm
from .models import Application, Company, Interview, Job, SavedJob, Service, ServiceRequest
from .services import match_score


# ---------------- Jobs ----------------
@login_required
def job_list(request):
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    workplace = request.GET.get("workplace", "")
    qs = Job.objects.filter(is_open=True).select_related("company", "poster")
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(skills__icontains=q) | Q(company__name__icontains=q) | Q(description__icontains=q))
    if kind in dict(Job.KINDS):
        qs = qs.filter(kind=kind)
    if workplace in dict(Job.WORKPLACES):
        qs = qs.filter(workplace=workplace)
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    jobs = list(page.object_list)
    saved = set(SavedJob.objects.filter(user=request.user, job__in=jobs).values_list("job_id", flat=True))
    applied = set(Application.objects.filter(applicant=request.user, job__in=jobs).values_list("job_id", flat=True))
    for j in jobs:
        j.match, j.matched, j.missing = match_score(request.user, j.skills)
        j.saved, j.applied = j.id in saved, j.id in applied
    jobs.sort(key=lambda j: -(j.match or 0)) if request.GET.get("sort") == "match" else None
    return render(request, "careers/job_list.html", {
        "jobs": jobs, "page": page, "q": q, "kind": kind, "workplace": workplace, "sort": request.GET.get("sort", ""),
        "kinds": Job.KINDS, "workplaces": Job.WORKPLACES,
    })


@login_required
def job_detail(request, pk):
    job = get_object_or_404(Job.objects.select_related("company", "poster"), pk=pk)
    mine = job.poster_id == request.user.id
    application = Application.objects.filter(job=job, applicant=request.user).first()
    score, matched, missing = match_score(request.user, job.skills)
    form = None
    if not mine and not application and job.accepting:
        from accounts.models import CVProfile

        has_cv = CVProfile.objects.filter(user=request.user, published=True).exists()
        initial = {"with_cv": has_cv}
        if request.method == "GET" and request.GET.get("draft"):
            from .services import draft_cover_letter

            initial["cover_letter"] = draft_cover_letter(request.user, job)
        form = ApplicationForm(request.POST or None, initial=initial, job=job)
        if not has_cv:
            del form.fields["with_cv"]
        if request.method == "POST" and form.is_valid():
            app = form.save(commit=False)
            app.job, app.applicant = job, request.user
            app.with_cv = bool(has_cv and form.cleaned_data.get("with_cv"))
            app.save()
            from .models import ApplicationAnswer

            ApplicationAnswer.objects.bulk_create([ApplicationAnswer(application=app, question=q, question_text=q.text[:200], answer=a[:500], meets=m) for q, a, m in form.answers()])
            notify(job.poster, request.user, "job_application", link=f"/careers/jobs/{job.pk}/applicants/")
            messages.success(request, _("Application sent."))
            return redirect(job)
    from growth.services import can_see_whatsapp, wa_link

    wa_url = wa_link(job.poster.whatsapp, _("Hi, I saw your job '%(t)s' on ProNet.") % {"t": job.title}) if not mine and can_see_whatsapp(request.user, job.poster) else ""
    return render(request, "careers/job_detail.html", {
        "wa_url": wa_url, "job": job, "mine": mine, "application": application, "form": form, "score": score, "matched": matched, "missing": missing,
        "saved": SavedJob.objects.filter(user=request.user, job=job).exists(),
    })


@login_required
def job_form(request, pk=None):
    job = get_object_or_404(Job, pk=pk, poster=request.user) if pk else None
    from .forms import JobQuestionFormSet

    form = JobForm(request.POST or None, instance=job, user=request.user)
    has_q = request.method != "POST" or "q-TOTAL_FORMS" in request.POST     # API-style posts without the questions block just keep them as they are
    qformset = JobQuestionFormSet(request.POST if has_q and request.method == "POST" else None, instance=job, prefix="q")
    if request.method == "POST" and form.is_valid() and (not has_q or qformset.is_valid()):
        obj = form.save(commit=False)
        obj.poster = request.user
        is_new = obj.pk is None
        obj.save()
        if has_q:
            qformset.instance = obj
            qs = qformset.save(commit=False)
            for d in qformset.deleted_objects:
                d.delete()
            for q in qs:
                q.job = obj
                q.save()
            for i, q in enumerate(obj.questions.all()):
                if q.order != i:
                    type(q).objects.filter(pk=q.pk).update(order=i)
        if is_new and obj.is_open:
            from .services import notify_job_alerts

            notify_job_alerts(obj)
        messages.success(request, _("Job saved."))
        if is_new:   # straight to the matching CVs, so the recruiter sees possible hires right away
            return redirect("careers:candidates", pk=obj.pk)
        return redirect(obj)
    return render(request, "careers/job_form.html", {"form": form, "qformset": qformset, "title": _("Edit job") if job else _("Post a job or project"), "back": "careers:jobs", "icon": "briefcase"})


@login_required
@require_POST
def job_toggle_save(request, pk):
    job = get_object_or_404(Job, pk=pk)
    obj, created = SavedJob.objects.get_or_create(user=request.user, job=job)
    if not created:
        obj.delete()
    return redirect(safe_next(request, job))


@login_required
@require_POST
def job_toggle_open(request, pk):
    job = get_object_or_404(Job, pk=pk, poster=request.user)
    job.is_open = not job.is_open
    job.save(update_fields=["is_open"])
    return redirect("careers:my_jobs")


@login_required
def my_jobs(request):
    jobs = Job.objects.filter(poster=request.user).annotate(app_count=Count("applications")).select_related("company")
    return render(request, "careers/my_jobs.html", {"jobs": jobs})


@login_required
def job_applicants(request, pk):
    job = get_object_or_404(Job, pk=pk, poster=request.user)
    apps = list(job.applications.select_related("applicant").prefetch_related("answers", "interviews"))
    for a in apps:
        a.match, a.matched, a.missing = match_score(a.applicant, job.skills)
    apps.sort(key=lambda a: -(a.match or 0))
    return render(request, "careers/applicants.html", {"job": job, "apps": apps, "statuses": Application.STATUSES})


@login_required
def job_candidates(request, pk):
    """Recommended resumes for this job: published CVs ranked by skills/title/location match, boosted CVs first."""
    from accounts import cvboost

    job = get_object_or_404(Job, pk=pk, poster=request.user)
    from .models import Shortlist

    return render(request, "careers/candidates.html", {"job": job, "rows": cvboost.candidates(job, request.user),
                                                       "shortlisted": set(Shortlist.objects.filter(recruiter=request.user).values_list("candidate_id", flat=True))})


@login_required
@require_POST
def shortlist_toggle(request, user_id):
    from accounts.models import User

    from .models import Shortlist

    cand = get_object_or_404(User, pk=user_id)
    job = Job.objects.filter(pk=request.POST.get("job") or 0, poster=request.user).first()
    if not Job.objects.filter(poster=request.user).exists():
        raise Http404
    row = Shortlist.objects.filter(recruiter=request.user, candidate=cand).first()
    if row:
        row.delete()
        messages.success(request, _("Removed from your shortlist."))
    else:
        Shortlist.objects.create(recruiter=request.user, candidate=cand, job=job)
        notify(cand, request.user, "cv_shortlisted", link=f"/careers/jobs/{job.pk}/" if job else "")
        messages.success(request, _("Added to your shortlist."))
    return redirect(safe_next(request, reverse("careers:shortlist")))


@login_required
def shortlist(request):
    from .models import Shortlist

    if request.method == "POST":          # save a note
        row = get_object_or_404(Shortlist, pk=request.POST.get("id"), recruiter=request.user)
        row.note = (request.POST.get("note") or "").strip()[:300]
        row.save(update_fields=["note"])
        messages.success(request, _("Note saved."))
        return redirect("careers:shortlist")
    rows = Shortlist.objects.filter(recruiter=request.user).select_related("candidate", "job", "candidate__cv")
    return render(request, "careers/shortlist.html", {"rows": rows})


@login_required
@require_POST
def application_status(request, pk):
    app = get_object_or_404(Application.objects.select_related("job"), pk=pk, job__poster=request.user)
    st = request.POST.get("status")
    if st in dict(Application.STATUSES):
        app.status = st
        app.save(update_fields=["status"])
        notify(app.applicant, request.user, "application_status", link="/careers/applications/")
    return redirect("careers:applicants", pk=app.job_id)


@login_required
def interview_new(request, pk):
    """Recruiter proposes an interview time to an applicant."""
    app = get_object_or_404(Application.objects.select_related("job", "applicant"), pk=pk, job__poster=request.user)
    form = InterviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        iv = form.save(commit=False)
        iv.application = app
        iv.save()
        if app.status in ("applied", "shortlisted"):
            app.status = "interviewing"
            app.save(update_fields=["status"])
        notify(app.applicant, request.user, "interview_new", link="/careers/applications/", note=app.job.title[:100])
        messages.success(request, _("Interview sent to %(n)s.") % {"n": app.applicant.full_name})
        return redirect("careers:applicants", pk=app.job_id)
    return render(request, "careers/interview_form.html", {"form": form, "app": app, "job": app.job})


@login_required
@require_POST
def interview_respond(request, pk):
    """Candidate: accept / decline / ask for another time. Recruiter: cancel or mark done."""
    iv = get_object_or_404(Interview.objects.select_related("application__job", "application__applicant"), pk=pk)
    app = iv.application
    action = request.POST.get("action")
    reply = (request.POST.get("reply") or "").strip()[:300]
    if request.user.id == app.applicant_id and iv.status in ("proposed", "accepted", "reschedule"):
        new = {"accept": "accepted", "decline": "declined", "reschedule": "reschedule"}.get(action)
        if not new:
            return redirect("careers:my_applications")
        iv.status, iv.reply = new, reply
        iv.save(update_fields=["status", "reply"])
        notify(app.job.poster, request.user, "interview_reply", link="/careers/jobs/%d/applicants/" % app.job_id, note="%s · %s" % (app.job.title[:60], iv.get_status_display()))
        return redirect("careers:my_applications")
    if request.user.id == app.job.poster_id and action in ("cancel", "done"):
        iv.status = "cancelled" if action == "cancel" else "done"
        iv.save(update_fields=["status"])
        if action == "cancel":
            notify(app.applicant, request.user, "interview_reply", link="/careers/applications/", note="%s · %s" % (app.job.title[:60], iv.get_status_display()))
        return redirect("careers:applicants", pk=app.job_id)
    raise Http404


@login_required
def my_applications(request):
    apps = Application.objects.filter(applicant=request.user).select_related("job__company").prefetch_related("interviews")
    saved = SavedJob.objects.filter(user=request.user).select_related("job__company")
    return render(request, "careers/my_applications.html", {"apps": apps, "saved": saved})


# ---------------- Companies / business pages ----------------
@login_required
def company_list(request):
    q = request.GET.get("q", "").strip()
    qs = Company.objects.annotate(job_count=Count("jobs", filter=Q(jobs__is_open=True), distinct=True), follower_count=Count("followers", distinct=True))
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(industry__icontains=q) | Q(tagline__icontains=q))
    page = Paginator(qs.order_by("-follower_count", "name"), 12).get_page(request.GET.get("page"))
    return render(request, "careers/company_list.html", {"page": page, "q": q})


@login_required
def company_detail(request, slug):
    from accounts.companies import company_key
    from accounts.models import Experience
    from feed.forms import CommentForm, PostForm
    from feed.services import attach_extras, feed_queryset, record_impressions

    c = get_object_or_404(Company.objects.select_related("owner"), slug=slug)
    posts = attach_extras(list(feed_queryset().filter(company=c)[:10]), request.user)
    record_impressions(posts, request.user)
    key = company_key(c.name)
    team = Experience.objects.filter(company_key=key, is_current=True).values("user").distinct().count()
    mine = c.can_manage(request.user)
    if not mine:
        from community.services import log_page_visit

        log_page_visit(c, request.user)
    return render(request, "careers/company_detail.html", {
        "c": c, "jobs": c.jobs.filter(is_open=True), "following": c.followers.filter(pk=request.user.pk).exists(),
        "follower_count": c.followers.count(), "mine": mine, "posts": posts, "team": team, "team_key": key,
        "post_form": PostForm() if mine else None, "comment_form": CommentForm(), "is_owner": c.owner_id == request.user.id,
        "can_message": not mine,
    })


@login_required
@require_POST
def company_post(request, slug):
    """Page ki taraf se post (sirf page owner). Followers ki feed me aati hai."""
    from feed.forms import PostForm

    c = get_object_or_404(Company, slug=slug)
    if not c.can_manage(request.user):
        raise Http404
    form = PostForm(request.POST, request.FILES)
    if form.is_valid():
        post = form.save(commit=False)
        post.author, post.company = request.user, c
        post.save()
        form.save_media(post)
        messages.success(request, _("Posted as %(name)s.") % {"name": c.name})
    else:
        for errs in form.errors.values():
            for e in errs:
                messages.error(request, e)
    return redirect(c)


@login_required
def company_form(request, slug=None):
    c = get_object_or_404(Company, slug=slug, owner=request.user) if slug else None
    form = CompanyForm(request.POST or None, request.FILES or None, instance=c)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.owner = request.user
        obj.save()
        messages.success(request, _("Business page saved."))
        return redirect(obj)
    return render(request, "careers/form.html", {"form": form, "title": _("Edit business page") if c else _("Create a business page"), "back": "careers:companies", "icon": "briefcase", "multipart": True})


@login_required
@require_POST
def company_follow(request, slug):
    c = get_object_or_404(Company, slug=slug)
    from community.models import FollowEvent

    if c.followers.filter(pk=request.user.pk).exists():
        c.followers.remove(request.user)
        FollowEvent.objects.create(company=c, user=request.user, followed=False)
    else:
        c.followers.add(request.user)
        FollowEvent.objects.create(company=c, user=request.user, followed=True)
        ref = request.session.pop("ad_ref", None)
        if ref:
            from ads.services import record_result

            record_result(ref, expect_company=c.pk)
        if not c.can_manage(request.user):
            notify(c.owner, request.user, "page_follow", link=c.get_absolute_url(), note=c.name)
    return redirect(c)


# ---------------- Services (clients hire professionals) ----------------
@login_required
def service_list(request):
    q = request.GET.get("q", "").strip()
    qs = Service.objects.filter(is_active=True).select_related("provider")
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(skills__icontains=q) | Q(category__icontains=q) | Q(description__icontains=q))
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(request, "careers/service_list.html", {"page": page, "q": q})


@login_required
def service_detail(request, pk):
    s = get_object_or_404(Service.objects.select_related("provider"), pk=pk)
    mine = s.provider_id == request.user.id
    form = None
    if not mine and s.is_active:
        form = ServiceRequestForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            r = form.save(commit=False)
            r.service, r.client = s, request.user
            r.save()
            notify(s.provider, request.user, "service_request", link="/careers/services/requests/")
            messages.success(request, _("Request sent to %(name)s.") % {"name": s.provider.full_name})
            return redirect("careers:my_requests")
    return render(request, "careers/service_detail.html", {"s": s, "mine": mine, "form": form})


@login_required
def service_form(request, pk=None):
    s = get_object_or_404(Service, pk=pk, provider=request.user) if pk else None
    form = ServiceForm(request.POST or None, instance=s)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.provider = request.user
        obj.save()
        messages.success(request, _("Service saved."))
        return redirect(obj)
    return render(request, "careers/form.html", {"form": form, "title": _("Edit service") if s else _("Offer a service"), "back": "careers:services", "icon": "briefcase"})


@login_required
def service_requests(request):
    """Provider ko aaye hue requests + unki apni offered services."""
    incoming = ServiceRequest.objects.filter(service__provider=request.user).select_related("service", "client")
    return render(request, "careers/service_requests.html", {"incoming": incoming, "services": Service.objects.filter(provider=request.user)})


@login_required
def my_requests(request):
    mine = ServiceRequest.objects.filter(client=request.user).select_related("service__provider")
    return render(request, "careers/my_requests.html", {"mine": mine})


@login_required
@require_POST
def request_status(request, pk):
    r = get_object_or_404(ServiceRequest.objects.select_related("service"), pk=pk, service__provider=request.user)
    st = request.POST.get("status")
    if st in dict(ServiceRequest.STATUSES) and st != "new":
        r.status = st
        r.save(update_fields=["status"])
        notify(r.client, request.user, "service_reply", link="/careers/services/my-requests/")
    return redirect("careers:service_requests")


@login_required
def job_alerts(request):
    from .forms import JobAlertForm
    from .models import JobAlert

    form = JobAlertForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if JobAlert.objects.filter(user=request.user).count() >= 10:
            messages.error(request, _("You can keep up to 10 job alerts."))
        else:
            a = form.save(commit=False)
            a.user = request.user
            a.save()
            messages.success(request, _("Job alert created. We will notify you about matching jobs."))
        return redirect("careers:alerts")
    return render(request, "careers/alerts.html", {"form": form, "alerts": JobAlert.objects.filter(user=request.user)})


@login_required
@require_POST
def job_alert_action(request, pk, action):
    from .models import JobAlert

    a = get_object_or_404(JobAlert, pk=pk, user=request.user)
    if action == "delete":
        a.delete()
        messages.info(request, _("Job alert removed."))
    else:
        a.active = not a.active
        a.save(update_fields=["active"])
    return redirect("careers:alerts")
