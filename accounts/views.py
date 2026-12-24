from django.conf import settings
from trust.services import annotate_experiences, reputation
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_GET, require_POST

from core import tz as tzh

from feed.services import feed_queryset, mark_liked, visible_to
from network.services import attach_relations, connected_ids, relation

from .forms import EducationForm, EmailLoginForm, ExperienceForm, PreferencesForm, ProfileForm, RegisterForm, SkillForm
from .companies import company_key
from .models import CVProfile, Education, Experience, Skill, User

SECTIONS = {
    "experience": (Experience, ExperienceForm, gettext_lazy("Experience")),
    "education": (Education, EducationForm, gettext_lazy("Education")),
}


class EmailLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["google_enabled"] = bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)
        return ctx

    def form_valid(self, form):
        resp = super().form_valid(form)
        if not self.request.POST.get("remember"):
            self.request.session.set_expiry(0)  # "Keep me signed in" unchecked: session ends when the browser closes
        return resp


def register(request):
    if request.user.is_authenticated:
        return redirect("feed:home")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        zone = request.POST.get("tz", "")
        if zone and tzh.is_valid_timezone(zone):  # browser ka timezone
            user.timezone = zone
            user.country = tzh.country_for_timezone(zone)
        lang = request.COOKIES.get("django_language")
        if lang in dict(settings.LANGUAGES):
            user.language = lang
        user.save()
        login(request, user)
        messages.success(request, _("Welcome to ProNet! Let's complete your profile."))
        return redirect("accounts:profile_edit")
    return render(request, "accounts/register.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("accounts:login")


@login_required
def profile_detail(request, slug):
    profile = get_object_or_404(User, slug=slug, is_active=True)
    if profile.id != request.user.id:
        from moderation import services as mod

        if mod.i_blocked(request.user, profile):
            return render(request, "moderation/blocked_profile.html", {"profile": profile})
        if not request.user.is_staff and (mod.is_blocked_between(request.user, profile) or profile.restriction in ("suspend", "ban")):
            raise Http404
    status, conn = relation(request.user, profile)
    if profile.id != request.user.id and profile.profile_visibility == "connections" and status != "connected" and not request.user.is_staff:
        return render(request, "accounts/profile_limited.html", {"profile": profile, "status": status})
    if profile.id != request.user.id:
        record_profile_view(request.user, profile)
    posts = mark_liked(visible_to(feed_queryset(), request.user).filter(author=profile, company__isnull=True).order_by("-pinned", "-created", "-id")[:10], request.user)
    from django.db.models import Count

    from proof.models import Endorsement
    from proof.services import badges, strength

    skills = list(profile.skills.annotate(endorse_total=Count("endorsements")))
    mine = set(Endorsement.objects.filter(endorser=request.user, skill__in=skills).values_list("skill_id", flat=True))
    for sk in skills:
        sk.endorsed = sk.id in mine
    from articles.models import Article

    extra = {
        "articles": list(Article.objects.filter(author=profile, status="published")[:5]),
        "verified": badges(profile), "projects": profile.projects.all(), "certifications": profile.certifications.all(),
        "services": profile.services.filter(is_active=True), "skills": skills,
    }
    if status == "self":
        extra["strength_score"], extra["strength_items"] = strength(profile)
        from creator.insights import profile_insights

        extra["insights"] = profile_insights(profile)
    from articles import donations as _don
    from creator import campaigns as _camps

    extra["campaigns"] = _camps.for_profile(profile)
    extra["can_run_campaign"] = status == "self" and _camps.can_run(profile)
    extra["don_symbol"] = _don.symbol()
    from growth.services import can_see_whatsapp, wa_link

    if status != "self" and can_see_whatsapp(request.user, profile):
        extra["wa_url"] = wa_link(profile.whatsapp, _("Hi %(n)s, I found you on ProNet.") % {"n": profile.first_name})
    return render(
        request,
        "accounts/profile.html",
        {
            "profile": profile,
            "is_me": status == "self",
            "rel_status": status,
            "rel_pk": conn.pk if conn else None,
            "experiences": annotate_experiences(profile.experiences.all()),
            "rep": reputation(profile),
            "educations": profile.educations.all(),
            "posts": posts,
            "connection_count": len(connected_ids(profile)),
            "skill_form": SkillForm(),
            **extra,
        },
    )


@login_required
def profile_edit(request):
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Profile updated."))
        return redirect(request.user.get_absolute_url())
    return render(request, "accounts/profile_edit.html", {"form": form})


@login_required
def section_form(request, section, pk=None):
    if section not in SECTIONS:
        raise Http404
    model, form_class, label = SECTIONS[section]
    instance = get_object_or_404(model, pk=pk, user=request.user) if pk else None
    form = form_class(request.POST or None, instance=instance)
    old_key = getattr(instance, "company_key", None)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.user = request.user
        obj.save()
        if section == "experience" and obj.company_key != old_key:
            from .companies import notify_colleagues

            n = notify_colleagues(request.user, obj)
            if n:
                messages.info(request, _("%(n)d colleague(s) at %(c)s were notified.") % {"n": n, "c": obj.company})
        messages.success(request, _("%(label)s saved.") % {"label": label})
        return redirect(request.user.get_absolute_url())
    return render(request, "accounts/section_form.html", {"form": form, "label": label, "editing": bool(pk), "section": section, "obj": instance})


@login_required
@require_POST
def section_delete(request, section, pk):
    if section not in SECTIONS:
        raise Http404
    model, _, label = SECTIONS[section]
    get_object_or_404(model, pk=pk, user=request.user).delete()
    messages.info(request, _("%(label)s entry deleted.") % {"label": label})
    return redirect(request.user.get_absolute_url())


@login_required
@require_POST
def skill_add(request):
    form = SkillForm(request.POST)
    if form.is_valid():
        try:
            Skill.objects.create(user=request.user, name=form.cleaned_data["name"])
        except IntegrityError:
            messages.info(request, _("You already have this skill."))
    else:
        messages.error(request, _("Please enter a skill name."))
    return redirect(request.user.get_absolute_url())


@login_required
@require_POST
def skill_delete(request, pk):
    get_object_or_404(Skill, pk=pk, user=request.user).delete()
    return redirect(request.user.get_absolute_url())


@login_required
def search(request):
    """People search with filters (company, skill, location, open to work, verified) and post search."""
    from moderation.services import users_for

    q = request.GET.get("q", "").strip()[:100]
    kind = request.GET.get("type") or ("posts" if q.startswith("#") else "people")
    if kind not in ("people", "posts"):
        kind = "people"
    f = {k: request.GET.get(k, "").strip()[:60] for k in ("company", "skill", "location")}
    f["open"] = request.GET.get("open") == "1"
    f["verified"] = request.GET.get("verified") == "1"
    has_filter = any(f.values())
    results, page, posts = [], None, []
    comment_form = None
    if kind == "people" and (q or has_filter):
        qs = users_for(User.objects.filter(is_active=True, is_staff=False), request.user)
        for term in q.split()[:5]:
            qs = qs.filter(
                Q(first_name__icontains=term) | Q(last_name__icontains=term) | Q(headline__icontains=term)
                | Q(location__icontains=term) | Q(skills__name__icontains=term) | Q(experiences__company__icontains=term)
            )
        if f["company"]:
            qs = qs.filter(experiences__company__icontains=f["company"])
        if f["skill"]:
            qs = qs.filter(skills__name__icontains=f["skill"])
        if f["location"]:
            qs = qs.filter(location__icontains=f["location"])
        if f["open"]:
            qs = qs.filter(open_to_work=True)
        if f["verified"]:
            qs = qs.filter(is_verified=True)
        qs = qs.distinct().order_by("-is_verified", "first_name", "last_name")
        page = Paginator(qs, 20).get_page(request.GET.get("page"))
        results = attach_relations(request.user, page.object_list)
    elif kind == "posts" and q:
        from feed.forms import CommentForm
        from feed.services import attach_extras

        items = visible_to(feed_queryset(request.user), request.user).filter(group__isnull=True)
        if q.startswith("#") and len(q) > 1 and " " not in q:
            items = items.filter(tags__tag=q[1:].lower())
        else:
            for term in q.lower().split()[:5]:
                items = items.filter(plain__contains=term)
        page = Paginator(items.distinct(), 10).get_page(request.GET.get("page"))
        posts = attach_extras(page.object_list, request.user)
        comment_form = CommentForm()
    qs_keep = request.GET.copy()
    qs_keep.pop("page", None)
    return render(request, "accounts/search.html", {"q": q, "kind": kind, "f": f, "has_filter": has_filter, "results": results, "posts": posts,
                                                   "page": page, "comment_form": comment_form, "keep": qs_keep.urlencode()})


@login_required
def preferences(request):
    form = PreferencesForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, _("Preferences saved."))
        response = redirect("accounts:preferences")
        response.set_cookie(settings.LANGUAGE_COOKIE_NAME, user.language, max_age=365 * 24 * 3600, samesite="Lax")
        return response
    return render(request, "accounts/preferences.html", {"form": form, "country_tz": tzh.country_tz_json()})


@login_required
def privacy(request):
    from .forms import PrivacyForm

    form = PrivacyForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Privacy settings saved."))
        return redirect("accounts:privacy")
    return render(request, "accounts/privacy.html", {"form": form})


@login_required
def company_list(request):
    from django.db.models import Count, Q

    q = request.GET.get("q", "").strip()
    qs = Experience.objects.exclude(company_key="")
    if q:
        qs = qs.filter(company__icontains=q)
    rows = qs.values("company_key").annotate(people=Count("user", distinct=True), current=Count("user", filter=Q(is_current=True), distinct=True)).order_by("-people")[:60]
    names = {}
    for e in Experience.objects.filter(company_key__in=[r["company_key"] for r in rows]).values_list("company_key", "company"):
        names.setdefault(e[0], e[1])
    for r in rows:
        r["name"] = names.get(r["company_key"], r["company_key"])
    mine = set(request.user.experiences.values_list("company_key", flat=True))
    return render(request, "accounts/company_list.html", {"rows": rows, "q": q, "mine": mine})


@login_required
def company_tree(request, key):
    from collections import Counter

    from network.services import attach_relations

    from .companies import LEVEL_NAMES, level_of

    exps = list(Experience.objects.filter(company_key=key, user__is_active=True).select_related("user"))
    if not exps:
        raise Http404
    name = Counter(e.company for e in exps).most_common(1)[0][0]
    # har user ka sab se relevant experience (current pehle)
    best = {}
    for e in exps:
        cur = best.get(e.user_id)
        if cur is None or (e.is_current, e.start_date) > (cur.is_current, cur.start_date):
            best[e.user_id] = e
    people = attach_relations(request.user, [e.user for e in best.values()])
    by_id = {p.id: p for p in people}
    levels = {i: [] for i in range(4)}
    alumni = []
    for e in best.values():
        e.person = by_id[e.user_id]
        (levels[level_of(e.title)] if e.is_current else alumni).append(e)
    for lst in list(levels.values()) + [alumni]:
        lst.sort(key=lambda x: (x.person.full_name or "").lower())
    tree = [(i, LEVEL_NAMES[i], levels[i]) for i in range(4) if levels[i]]
    from careers.models import Company

    page = next((c for c in Company.objects.all() if company_key(c.name) == key), None)
    return render(request, "accounts/company_tree.html", {
        "name": name, "key": key, "tree": tree, "alumni": alumni, "total": len(best), "current": sum(len(l) for l in levels.values()),
        "page": page, "me_in": request.user.id in best,
    })


def record_profile_view(viewer, profile):
    """Profile visit log + notification (24 ghante me ek viewer se ek hi). Private browsing me naam nahi, notification nahi."""
    from datetime import timedelta

    from django.utils import timezone

    from notifications.services import notify

    from .models import ProfileView

    since = timezone.now() - timedelta(hours=24)
    if ProfileView.objects.filter(viewer=viewer, profile=profile, created__gte=since).exists():
        return
    anon = viewer.private_profile_views
    ProfileView.objects.create(viewer=viewer, profile=profile, anonymous=anon)
    if not anon:
        notify(profile, viewer, "profile_view", link=viewer.get_absolute_url())


@login_required
def profile_views(request):
    """Who viewed your profile."""
    from datetime import timedelta

    from django.utils import timezone

    from feed.services import daily_series

    from .models import ProfileView

    now = timezone.now()
    qs = ProfileView.objects.filter(profile=request.user)
    last7, last30 = qs.filter(created__gte=now - timedelta(days=7)).count(), qs.filter(created__gte=now - timedelta(days=30)).count()
    seen, rows = set(), []
    for v in qs.filter(created__gte=now - timedelta(days=30), anonymous=False).select_related("viewer"):
        if v.viewer_id not in seen:
            seen.add(v.viewer_id)
            rows.append(v)
    people = attach_relations(request.user, [v.viewer for v in rows[:50]])
    by_id = {p.id: p for p in people}
    for v in rows[:50]:
        v.person = by_id[v.viewer_id]
    anon = qs.filter(created__gte=now - timedelta(days=30), anonymous=True).count()
    return render(request, "accounts/profile_views.html", {
        "rows": rows[:50], "last7": last7, "last30": last30, "anon": anon, "series": daily_series(qs, 14),
        "private": request.user.private_profile_views,
    })


@login_required
@require_GET
def lookup(request, kind):
    """Autocomplete for skills, cities, companies and universities (companies and universities come with a logo)."""
    from . import lookup as lk

    q = (request.GET.get("q") or "").strip()[:80]
    if kind == "skill":
        items = lk.skill_suggestions(q, request.user, include_have=request.GET.get("all") == "1")
    elif kind == "city":
        items = lk.city_suggestions(q)
    elif kind in ("company", "school"):
        items = lk.org_suggestions(kind, q)
    else:
        raise Http404
    return JsonResponse({"items": items})


# ---------------------------------------------------------------- profile cover gallery
@login_required
def covers(request):
    from .forms import CoverUploadForm
    from .models import CoverImage
    form = CoverUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        if request.user.covers.count() >= CoverImage.MAX_PER_USER:
            messages.error(request, _("Your cover gallery is full (%(n)d pictures). Delete one first.") % {"n": CoverImage.MAX_PER_USER})
        else:
            c = CoverImage.objects.create(user=request.user, image=form.cleaned_data["image"])
            if form.cleaned_data.get("use"):
                _use_cover(request.user, c)
            messages.success(request, _("Cover added to your gallery."))
            return redirect("accounts:covers")
    items = list(request.user.covers.all())
    cur = request.user.banner.name if request.user.banner else ""
    for c in items:
        c.current = bool(cur) and c.image.name == cur
    return render(request, "accounts/covers.html", {"form": form, "items": items, "has_banner": bool(cur), "max": CoverImage.MAX_PER_USER})


def _use_cover(user, cover):
    user.banner.name = cover.image.name      # same stored file, so nothing is uploaded or compressed twice
    user.save(update_fields=["banner"])


@login_required
@require_POST
def cover_use(request, pk):
    c = get_object_or_404(request.user.covers, pk=pk)
    _use_cover(request.user, c)
    messages.success(request, _("This is now your profile cover."))
    return redirect("accounts:covers")


@login_required
@require_POST
def cover_clear(request):
    request.user.banner = ""
    request.user.save(update_fields=["banner"])
    messages.info(request, _("Cover removed. The pictures stay in your gallery."))
    return redirect("accounts:covers")


@login_required
@require_POST
def cover_delete(request, pk):
    c = get_object_or_404(request.user.covers, pk=pk)
    if request.user.banner and request.user.banner.name == c.image.name:
        request.user.banner = ""
        request.user.save(update_fields=["banner"])
    c.image.delete(save=False)
    c.delete()
    messages.info(request, _("Cover deleted."))
    return redirect("accounts:covers")


def _my_cv(user):
    return CVProfile.objects.filter(user=user).first()


@login_required
def cv_builder(request):
    """Pick a template and sections, preview the CV, save it, publish it to recruiters, boost it, download the PDF."""
    from . import cv, cvboost

    saved = _my_cv(request.user)
    opt = cv.Options.from_request(request.GET, saved)
    data = cv.collect(request.user, opt)
    if saved is None and not request.GET.get("go"):          # first visit: start from what the profile already holds
        opt.headline, opt.summary = data["headline"], data["summary"]
    boost = cvboost.active(request.user)
    return render(request, "accounts/cv_builder.html", {
        "opt": opt, "cv": data, "templates": cv.TEMPLATES, "accents": cv.ACCENTS, "sections": cv.SECTIONS,
        "query": request.GET.urlencode(), "empty": not (data["experience"] or data["education"] or data["skills"]),
        "saved": saved, "boost": boost, "free_left": cvboost.free_left(request.user), "boost_price": cvboost.price(),
        "boost_days": settings.CV_BOOST_DAYS, "sym": _sym(),
    })


def _sym():
    from articles.donations import symbol

    return symbol()


@login_required
@require_POST
def cv_save(request):
    from . import cv

    saved = _my_cv(request.user) or CVProfile(user=request.user)
    opt = cv.Options.from_request(dict(request.POST.items(), go="1"))
    opt.save_to(saved)
    saved.save()
    messages.success(request, _("Your CV was saved."))
    return redirect("accounts:cv")


@login_required
@require_POST
def cv_publish(request):
    from django.utils import timezone

    cvp = _my_cv(request.user)
    if cvp is None:
        messages.error(request, _("Save your CV first."))
        return redirect("accounts:cv")
    cvp.published = not cvp.published
    cvp.published_at = timezone.now() if cvp.published else None
    cvp.save(update_fields=["published", "published_at"])
    messages.success(request, _("Your CV is now visible to recruiters who post jobs.") if cvp.published else _("Your CV is hidden from recruiters."))
    return redirect("accounts:cv")


@login_required
@require_POST
def cv_boost(request):
    from . import cvboost

    try:
        b = cvboost.boost(request.user, use_wallet=bool(request.POST.get("paid")))
        messages.success(request, _("Your CV is boosted until %(d)s.") % {"d": b.ends.strftime("%d %b")})
    except cvboost.BoostError as e:
        messages.error(request, str(e))
    return redirect("accounts:cv")


def _tell_cv_viewed(viewer, owner):
    """One "viewed your CV" alert per recruiter per day, never spammy."""
    from datetime import timedelta

    from django.utils import timezone

    from notifications.models import Notification
    from notifications.services import notify

    if not Notification.objects.filter(recipient=owner, actor=viewer, kind="cv_viewed", created__gte=timezone.now() - timedelta(days=1)).exists():
        notify(owner, viewer, "cv_viewed", link="/me/cv/")


def _recruiter_cv(request, user_id):
    """(owner, CVProfile) if the viewer may open this CV: the owner; a job poster when the CV is published;
    or a job poster whose applicant attached their CV when applying (stays open even if unpublished later)."""
    from careers.models import Application, Job
    from moderation.services import users_for

    owner = get_object_or_404(User, pk=user_id)
    cvp = get_object_or_404(CVProfile, user=owner)
    if owner.pk != request.user.pk:
        attached = Application.objects.filter(applicant=owner, job__poster=request.user, with_cv=True).exists()
        if not attached and (not cvp.published or not Job.objects.filter(poster=request.user).exists()):
            raise Http404
        get_object_or_404(users_for(User.objects.filter(pk=owner.pk), request.user))
    return owner, cvp


@login_required
def cv_view(request, user_id):
    from . import cv

    owner, cvp = _recruiter_cv(request, user_id)
    opt = cv.Options.from_profile(cvp)
    if owner.pk != request.user.pk:
        CVProfile.objects.filter(pk=cvp.pk).update(views=F("views") + 1)
        _tell_cv_viewed(request.user, owner)
    return render(request, "accounts/cv_view.html", {"owner": owner, "opt": opt, "cv": cv.collect(owner, opt), "is_owner": owner.pk == request.user.pk})


@login_required
def cv_view_pdf(request, user_id):
    from django.http import HttpResponse
    from django.utils.text import slugify

    from . import cv

    owner, cvp = _recruiter_cv(request, user_id)
    opt = cv.Options.from_profile(cvp)
    resp = HttpResponse(cv.build_pdf(cv.collect(owner, opt), opt), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{slugify(owner.full_name) or "cv"}-cv.pdf"'
    resp["Cache-Control"] = "private, no-store"
    return resp


@login_required
def cv_pdf(request):
    from django.http import HttpResponse
    from django.utils.text import slugify

    from . import cv

    opt = cv.Options.from_request(request.GET, _my_cv(request.user))
    data = cv.collect(request.user, opt)
    pdf = cv.build_pdf(data, opt)
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{slugify(request.user.full_name) or "cv"}-cv.pdf"'
    resp["Cache-Control"] = "private, no-store"
    return resp


@login_required
def cv_import(request):
    """Upload an old CV (PDF/DOCX): suggests skills; the member ticks the ones to add. The file itself is not kept."""
    from . import cvimport

    have = list(request.user.skills.values_list("name", flat=True))
    suggestions, error = None, ""
    if request.method == "POST" and request.POST.get("add"):
        added = 0
        for name in request.POST.getlist("skill")[:30]:
            name = name.strip()[:60]
            if name and not request.user.skills.filter(name__iexact=name).exists():
                Skill.objects.create(user=request.user, name=name)
                added += 1
        messages.success(request, _("%(n)s skills added to your profile.") % {"n": added})
        return redirect("accounts:cv")
    if request.method == "POST" and request.FILES.get("file"):
        try:
            text = cvimport.text_of(request.FILES["file"])
            known = list(Skill.objects.values_list("name", flat=True).distinct()[:2000])
            suggestions = cvimport.suggest_skills(text, have, known)
        except cvimport.ImportError_ as e:
            error = _(str(e))
    return render(request, "accounts/cv_import.html", {"suggestions": suggestions, "error": error})
