from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext as _

from careers.models import Job

from . import provider
from .models import AIRun
from .tools import TOOLS

DAILY_CAP = getattr(settings, "AI_DAILY_LIMIT", 30)


@login_required
def home(request):
    tools = [(slug, t[0], t[1], t[2]) for slug, t in TOOLS.items()]
    return render(request, "ai/home.html", {"tools": tools, "api": provider.api_enabled(), "history": request.user.ai_runs.all()[:6]})


@login_required
def tool(request, slug):
    if slug not in TOOLS:
        raise Http404
    title, desc, icon, fn, needs_text, needs_job = TOOLS[slug]
    ctx = {"slug": slug, "title": title, "desc": desc, "icon": icon, "needs_text": needs_text, "needs_job": needs_job,
           "api": provider.api_enabled(), "jobs": Job.objects.filter(is_open=True)[:40] if needs_job else [],
           "job_id": request.GET.get("job", "")}
    if request.method == "POST":
        today = AIRun.objects.filter(user=request.user, created__date=timezone.localdate()).count()
        data = {"text": request.POST.get("text", "").strip()[:1500], "job": request.POST.get("job", "")}
        ctx["text"], ctx["job_id"] = data["text"], data["job"]
        if today >= DAILY_CAP:
            ctx["error"] = _("Daily AI limit reached. Try again tomorrow.")
        else:
            system, prompt, fallback = fn(request.user, data)
            out = provider.complete(system, prompt) if prompt else None
            used = bool(out)
            out = out or fallback
            AIRun.objects.create(user=request.user, tool=slug, prompt=data["text"], output=out, used_api=used)
            ctx.update(output=out, used_api=used)
    return render(request, "ai/tool.html", ctx)
