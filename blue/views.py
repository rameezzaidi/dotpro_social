import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import services
from .forms import JobForm, ProfileForm
from .models import TRADES, BlueJob, BlueProfile


def _filters(request, qs):
    trade, city = request.GET.get("trade", ""), (request.GET.get("city") or "").strip()
    if trade:
        qs = qs.filter(trade=trade)
    if city:
        qs = qs.filter(city__icontains=city)
    return qs, trade, city


@login_required
def jobs(request):
    qs, trade, city = _filters(request, BlueJob.objects.filter(is_open=True).exclude(poster__restriction__in=("suspend", "ban")))
    return render(request, "blue/jobs.html", {"rows": qs[:60], "trades": TRADES, "trade": trade, "city": city, "tab": "jobs", "mine": BlueProfile.objects.filter(user=request.user).first()})


@login_required
def job(request, pk):
    j = get_object_or_404(BlueJob, pk=pk)
    prof = BlueProfile.objects.filter(user=request.user).first()
    wa = ""
    if prof:
        from growth.services import wa_link

        wa = wa_link(j.phone, services.wa_text_for_job({"name": prof.name, "trade": prof.trade, "city": prof.city, "years": prof.years}, j))
    return render(request, "blue/job.html", {"j": j, "prof": prof, "wa": wa, "mine": j.poster_id == request.user.id})


@login_required
def job_new(request):
    form = JobForm(request.POST or None, initial={"phone": request.user.whatsapp} if getattr(request.user, "whatsapp", "") else None)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.poster = request.user
        obj.save()
        messages.success(request, _("Job posted."))
        return redirect(obj)
    return render(request, "blue/form.html", {"form": form, "title": _("Post a job"), "tab": "post"})


@login_required
@require_POST
def job_close(request, pk):
    j = get_object_or_404(BlueJob, pk=pk, poster=request.user)
    j.is_open = False
    j.save(update_fields=["is_open"])
    messages.success(request, _("Job closed."))
    return redirect("blue:jobs")


@login_required
def workers(request):
    qs, trade, city = _filters(request, BlueProfile.objects.filter(available=True))
    return render(request, "blue/workers.html", {"rows": qs[:60], "trades": TRADES, "trade": trade, "city": city, "tab": "workers"})


@login_required
def me(request):
    inst = BlueProfile.objects.filter(user=request.user).first()
    form = ProfileForm(request.POST or None, instance=inst, initial={"name": request.user.full_name, "consent": bool(inst)})
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.user = request.user
        obj.source = obj.source or "web"
        obj.save()
        messages.success(request, _("Your work profile is live. Employers can contact you on WhatsApp."))
        return redirect("blue:jobs")
    return render(request, "blue/form.html", {"form": form, "title": _("Quick work profile"), "tab": "me", "intro": _("Just your phone number, your trade and your city. No CV needed.")})


# ------------------------------------------------------------------ WhatsApp Cloud API webhook
@csrf_exempt
def webhook(request):
    if request.method == "GET":     # Meta's one-time verification
        token = getattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
        if token and request.GET.get("hub.mode") == "subscribe" and request.GET.get("hub.verify_token") == token:
            return HttpResponse(request.GET.get("hub.challenge", ""))
        return HttpResponse(status=403)
    if request.method != "POST":
        return HttpResponse(status=405)
    if not services.signature_ok(request.body, request.headers.get("X-Hub-Signature-256", "")):
        return HttpResponse(status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    for phone, name, text in services.extract_messages(payload):
        reply = services.handle_incoming(phone, name, text)
        services.send_whatsapp(services.clean_phone(phone), reply)
    return JsonResponse({"ok": True})
