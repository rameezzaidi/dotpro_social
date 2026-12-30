from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import services
from .forms import CampaignForm
from .models import AdCampaign, AdDay, AdSeen


def _range(request):
    key = request.GET.get("range", "7")
    today = timezone.localdate()
    if key == "30":
        return key, today - timedelta(days=29), today
    if key == "all":
        return key, today - timedelta(days=89), today
    return "7", today - timedelta(days=6), today


@login_required
def dashboard(request):
    services.settle_due(request.user)
    key, since, until = _range(request)
    mine = AdCampaign.objects.filter(owner=request.user)
    status = request.GET.get("status", "")
    rows = mine.filter(status=status) if status in dict(AdCampaign.STATUS) else mine
    days = AdDay.objects.filter(campaign__owner=request.user, day__gte=since, day__lte=until)
    tot = services.totals(days, mine)
    chart = services.series(days, since, until)
    page = Paginator(rows, 15).get_page(request.GET.get("page"))
    for c in page:
        c.t = services.totals(c.days.all())
    from creator.services import wallet_for

    return render(request, "ads/dashboard.html", {
        "page": page, "tot": tot, "chart": chart, "range": key, "status": status, "statuses": AdCampaign.STATUS,
        "balance": wallet_for(request.user).balance, "active_count": mine.filter(status="active").count(),
        "peak": max([d["impressions"] for d in chart] + [1]),
    })


def _targets(user):
    from careers.models import Company
    from feed.models import Post
    from leadgen.models import LeadForm

    posts = Post.objects.filter(author=user, group__isnull=True, audience="public", is_reel=False, company__isnull=True).order_by("-created")[:30]
    pages = Company.objects.filter(Q(owner=user) | Q(admins=user)).distinct()
    forms_ = LeadForm.objects.filter(owner=user, is_active=True)
    return posts, pages, forms_


@login_required
def new(request):
    from careers.models import Company
    from creator.services import wallet_for
    from feed.models import Post
    from leadgen.models import LeadForm
    from core.richtext import to_text

    posts, pages, forms_ = _targets(request.user)
    initial = {"cta": "learn", "days": 7}
    pre = {}
    if request.GET.get("post"):
        pre = {"objective": "post", "post": request.GET["post"]}
    elif request.GET.get("page"):
        pre = {"objective": "page", "company": request.GET["page"], "cta": "follow"}
    elif request.GET.get("form"):
        pre = {"objective": "leads", "lead_form": request.GET["form"], "cta": "signup"}
    form = CampaignForm(request.POST or None, initial={**initial, **pre})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        obj, target = d["objective"], None
        try:
            if obj == "post":
                target = get_object_or_404(Post, pk=d["post"] or 0, author=request.user)
            elif obj == "page":
                target = get_object_or_404(Company, pk=d["company"] or 0)
            elif obj == "leads":
                target = get_object_or_404(LeadForm, pk=d["lead_form"] or 0, owner=request.user)
            c = services.create_campaign(request.user, obj, target, d["name"], d["headline"], d["cta"], d["countries"], d["skills"], d["network_only"], d["budget"], d["days"], d["daily_budget"])
            messages.success(request, _("Your campaign is live. It starts reaching people now."))
            return redirect(c)
        except services.AdError as e:
            messages.error(request, str(e))
    previews = {p.pk: (to_text(p.body) or "")[:140] for p in posts}
    return render(request, "ads/new.html", {
        "form": form, "posts": posts, "pages": pages, "lead_forms": forms_, "previews": previews, "balance": wallet_for(request.user).balance,
        "cpm": services.cpm(), "min_budget": __import__("django.conf", fromlist=["settings"]).settings.ADS_MIN_BUDGET,
        "pre": pre,
    })


def _mine(request, pk):
    return get_object_or_404(AdCampaign, pk=pk, owner=request.user)


@login_required
def detail(request, pk):
    c = _mine(request, pk)
    services.settle_due(request.user)
    c.refresh_from_db()
    days = c.days.all()
    since = timezone.localdate() - timedelta(days=13)
    chart = services.series(days, since, timezone.localdate())
    t = services.totals(days, [c])
    extra = {}
    if c.objective == "post" and c.post_id:
        from feed.models import Comment, Like

        extra = {"likes": Like.objects.filter(post=c.post, created__gte=c.starts).count(),
                 "comments": Comment.objects.filter(post=c.post, created__gte=c.starts).count()}
    return render(request, "ads/detail.html", {"c": c, "t": t, "chart": chart, "peak": max([d["impressions"] for d in chart] + [1]), "extra": extra,
                                                 "table": list(reversed(chart))[:14], "countries": c.country_list})


@login_required
@require_POST
def status(request, pk, action):
    c = _mine(request, pk)
    if action not in ("pause", "resume", "stop"):
        raise Http404
    back = services.set_status(c, {"pause": "paused", "resume": "active", "stop": "stopped"}[action])
    if action == "stop":
        messages.success(request, _("Campaign stopped. %(n)s was returned to your wallet.") % {"n": back})
    return redirect(c)


@login_required
@require_POST
def add_budget(request, pk):
    c = _mine(request, pk)
    try:
        services.add_budget(c, request.POST.get("amount", "0") or "0")
        messages.success(request, _("Budget added."))
    except (services.AdError, ArithmeticError, ValueError) as e:
        messages.error(request, str(e) if isinstance(e, services.AdError) else _("Enter a valid amount."))
    return redirect(c)


@login_required
def click(request, pk):
    """Counts the click once per member, then sends them to what the ad promotes."""
    c = get_object_or_404(AdCampaign.objects.select_related("post", "company", "lead_form", "owner"), pk=pk)
    if c.owner_id != request.user.id:
        services.record_click(c, request.user)
    if c.objective == "post" and c.post_id:
        return redirect("feed:post_detail", c.post_id)
    if c.objective == "page" and c.company_id:
        request.session["ad_ref"] = c.pk
        return redirect(c.company)
    if c.objective == "leads" and c.lead_form_id:
        return redirect(f"{c.lead_form.get_absolute_url()}?src=ad{c.pk}")
    return redirect(c.owner.get_absolute_url())


@login_required
@require_POST
def hide(request, pk):
    c = get_object_or_404(AdCampaign, pk=pk)
    services.hide(c, request.user)
    messages.success(request, _("Thanks. You will not see this ad again."))
    from core.utils import safe_next

    return redirect(safe_next(request, "feed:home"))
