from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import services
from .forms import LeadFormForm, PublicLeadForm
from .models import Lead, LeadForm


def _mine(request, pk):
    return get_object_or_404(LeadForm, pk=pk, owner=request.user)


@login_required
def dashboard(request):
    forms_ = request.user.lead_forms.annotate(total=Count("leads"), fresh=Count("leads", filter=Q(leads__status="new")))
    leads = Lead.objects.filter(form__owner=request.user)
    stats = {s: leads.filter(status=s).count() for s, _l in Lead.STATUS}
    stats["all"] = sum(stats.values())
    return render(request, "leadgen/dashboard.html", {"forms": forms_, "stats": stats, "can_add": forms_.count() < services.MAX_FORMS})


@login_required
def form_edit(request, pk=None):
    obj = _mine(request, pk) if pk else None
    if not obj and request.user.lead_forms.count() >= services.MAX_FORMS:
        messages.error(request, _("You can have up to %(n)s lead forms.") % {"n": services.MAX_FORMS})
        return redirect("leadgen:dashboard")
    form = LeadFormForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        f = form.save(commit=False)
        f.owner = request.user
        f.save()
        if f.show_on_profile:                         # one profile button at a time
            request.user.lead_forms.exclude(pk=f.pk).update(show_on_profile=False)
        messages.success(request, _("Lead form saved."))
        return redirect("leadgen:inbox", f.pk)
    return render(request, "leadgen/form_edit.html", {"form": form, "obj": obj})


@login_required
@require_POST
def form_delete(request, pk):
    _mine(request, pk).delete()
    messages.success(request, _("Lead form deleted."))
    return redirect("leadgen:dashboard")


@login_required
def inbox(request, pk):
    f = _mine(request, pk)
    qs = f.leads.all()
    status = request.GET.get("status", "")
    if status in dict(Lead.STATUS):
        qs = qs.filter(status=status)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q) | Q(company__icontains=q) | Q(message__icontains=q))
    from django.core.paginator import Paginator

    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    counts = {s: f.leads.filter(status=s).count() for s, _l in Lead.STATUS}
    rate = round(100 * sum(counts.values()) / f.views) if f.views else 0
    return render(request, "leadgen/inbox.html", {"f": f, "page": page, "status": status, "q": q, "statuses": Lead.STATUS, "counts": counts, "rate": rate,
                                                   "public_url": request.build_absolute_uri(f.get_absolute_url())})


@login_required
def export_csv(request, pk):
    f = _mine(request, pk)
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="leads-{f.slug}.csv"'
    resp.write("\ufeff")
    return services.write_csv(resp, f.leads.all(), f)


@login_required
@require_POST
def lead_update(request, pk):
    lead = get_object_or_404(Lead, pk=pk, form__owner=request.user)
    st = request.POST.get("status")
    if st in dict(Lead.STATUS):
        lead.status = st
    if "note" in request.POST:
        lead.note = request.POST["note"].strip()[:500]
    lead.save(update_fields=["status", "note"])
    return redirect("leadgen:inbox", lead.form_id)


@login_required
@require_POST
def lead_delete(request, pk):
    lead = get_object_or_404(Lead, pk=pk, form__owner=request.user)
    fid = lead.form_id
    lead.delete()
    messages.success(request, _("Lead deleted."))
    return redirect("leadgen:inbox", fid)


def public(request, slug):
    f = get_object_or_404(LeadForm.objects.select_related("owner"), slug=slug)
    if not f.is_active or not f.owner.is_active:
        return render(request, "leadgen/closed.html", {"f": f}, status=410)
    if request.user.is_authenticated:
        from moderation.services import is_blocked_between

        if is_blocked_between(request.user, f.owner):
            raise Http404
    form = PublicLeadForm(f, request.POST or None, initial=({"name": request.user.full_name, "email": request.user.email} if request.user.is_authenticated else None))
    if request.method == "POST":
        ip = services.ip_of(request)
        if form.is_valid():
            d = form.cleaned_data
            if d.get("site_url"):                      # bots fill the hidden field; pretend it worked
                return redirect("leadgen:thanks", f.slug)
            if services.rate_limited(f, ip):
                messages.error(request, _("Too many requests. Please try again later."))
            elif services.is_duplicate(f, d["email"]):
                return redirect("leadgen:thanks", f.slug)
            else:
                lead = Lead.objects.create(
                    form=f, user=request.user if request.user.is_authenticated else None, name=d["name"].strip(), email=d["email"].lower(),
                    phone=d.get("phone", ""), company=d.get("company", ""), message=d.get("message", "").strip(), answer=d.get("answer", "").strip(),
                    source=(request.GET.get("src") or "")[:20], ip_hash=ip)
                _notify_owner(f, lead, request.user if request.user.is_authenticated else None)
                if lead.source.startswith("ad") and lead.source[2:].isdigit():
                    from ads.services import record_result

                    record_result(int(lead.source[2:]), expect_form=f.pk)
                return redirect("leadgen:thanks", f.slug)
    else:
        key = f"lf_seen_{f.pk}"
        if not request.session.get(key):
            LeadForm.objects.filter(pk=f.pk).update(views=F("views") + 1)
            request.session[key] = 1
    return render(request, "leadgen/public.html", {"f": f, "form": form})


def _notify_owner(f, lead, submitter):
    from moderation.services import system_actor
    from notifications.services import notify

    try:
        notify(f.owner, submitter or system_actor(), "lead_new", link=f"/leads/{f.pk}/", note=f"{lead.name} · {f.title}")
    except Exception:
        pass


def thanks(request, slug):
    f = get_object_or_404(LeadForm, slug=slug)
    return render(request, "leadgen/thanks.html", {"f": f})
