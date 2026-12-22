import json
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from notifications.services import notify

from . import services as svc
from .forms import StartForm
from .models import IdentityVerification

User = get_user_model()


def _staff_only(request):
    if not (request.user.is_authenticated and request.user.is_staff):
        raise Http404


# ---------------------------------------------------------------- user side
@login_required
def status(request):
    cur = request.user.verifications.exclude(status="draft").first()
    return render(request, "verification/status.html", {"v": cur, "verified": request.user.is_verified})


@login_required
def start(request):
    u = request.user
    if u.is_verified or u.verifications.filter(status__in=["pending", "approved"]).exists():
        return redirect("verification:status")
    form = StartForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        if svc.attempts_today(u) >= svc.MAX_ATTEMPTS_PER_DAY:
            form.add_error(None, _("Too many attempts today. Please try again tomorrow."))
        else:
            dt, number = form.cleaned_data["doc_type"], form.cleaned_data["number"]
            h = svc.hash_id(dt, number)
            if IdentityVerification.objects.filter(id_hash=h, status__in=["pending", "approved"]).exists():
                form.add_error("id_number", _("This document is already verified or under review on ProNet. One ID can be used for only one account."))
            else:
                for old in u.verifications.filter(status="draft"):
                    svc.purge_files(old)
                    old.delete()
                v = IdentityVerification.objects.create(user=u, doc_type=dt, id_hash=h, id_last4=number[-4:])
                v.document.save(form.cleaned_data["document"].name, form.cleaned_data["document"], save=True)
                return redirect("verification:liveness", pk=v.pk)
    return render(request, "verification/start.html", {"form": form})


@login_required
def liveness(request, pk):
    v = get_object_or_404(IdentityVerification, pk=pk, user=request.user, status="draft")
    if request.method == "POST":
        return _submit(request, v)
    v.challenge = svc.new_challenge()
    v.challenge_token = svc.sign_challenge(request.user.id, v.challenge)
    v.challenge_issued = timezone.now()
    v.save(update_fields=["challenge", "challenge_token", "challenge_issued"])
    cfg = {"steps": v.challenge, "token": v.challenge_token, "post": request.path}
    return render(request, "verification/liveness.html", {"v": v, "cfg": cfg})


def _fail(msg, code=400):
    return JsonResponse({"ok": False, "error": msg}, status=code)


def _submit(request, v):
    token = request.POST.get("token", "")
    if token != v.challenge_token or not svc.check_challenge(token, request.user.id, v.challenge):
        return _fail(_("This check expired. Reload the page and try again."))
    video, selfie = request.FILES.get("video"), request.FILES.get("selfie")
    if not video or not selfie:
        return _fail(_("The video or the photo is missing."))
    if video.size > svc.MAX_VIDEO_BYTES or video.size < 20_000:
        return _fail(_("The video is empty or too large."))
    if not svc.looks_like_video(video.read(16)):
        return _fail(_("The video file is not valid."))
    video.seek(0)
    if selfie.size > svc.MAX_IMAGE_BYTES or not svc.looks_like_image(selfie.read(16)):
        return _fail(_("The photo is not valid."))
    selfie.seek(0)
    try:
        meta = json.loads(request.POST.get("meta", "{}"))
        reported = [s.get("step") for s in meta.get("steps", [])]
        dur = int(meta.get("duration_ms", 0))
    except (ValueError, TypeError, AttributeError):
        return _fail(_("The check data is invalid."))
    if reported != v.challenge:
        return _fail(_("The steps do not match this check. Please try again."))
    if dur < 4000 or dur > 180_000:
        return _fail(_("The video is too short. Follow every step slowly."))
    v.video.save(video.name or "v.webm", video, save=False)
    v.selfie.save(selfie.name or "s.jpg", selfie, save=False)
    v.liveness = {k: meta.get(k) for k in ("steps", "assisted", "duration_ms", "max_faces", "ua")}
    v.status, v.submitted = "pending", timezone.now()
    try:
        with transaction.atomic():
            v.save()
    except IntegrityError:
        svc.purge_files(v)
        return _fail(_("This document is already verified or under review on ProNet."), 409)
    for staff in User.objects.filter(is_staff=True, is_active=True)[:20]:
        notify(staff, request.user, "verification_submitted", link=v.get_absolute_url())
    messages.success(request, _("Submitted. We will review your verification shortly."))
    return JsonResponse({"ok": True, "redirect": "/verify/"})


# ---------------------------------------------------------------- files (private)
@login_required
def file(request, pk, kind):
    v = get_object_or_404(IdentityVerification, pk=pk)
    if not (request.user.is_staff or v.user_id == request.user.id):
        raise Http404
    if kind not in ("document", "selfie", "video"):
        raise Http404
    f = getattr(v, kind)
    if not f:
        raise Http404
    try:
        resp = FileResponse(f.open("rb"))
    except FileNotFoundError:
        raise Http404
    resp["Cache-Control"] = "private, no-store"
    resp["X-Content-Type-Options"] = "nosniff"
    if kind == "video":
        resp["Content-Type"] = "video/webm" if f.name.endswith("webm") else "video/mp4"
    return resp


# ---------------------------------------------------------------- staff review
@login_required
def review_list(request):
    _staff_only(request)
    tab = request.GET.get("tab", "pending")
    qs = IdentityVerification.objects.exclude(status="draft").select_related("user")
    qs = qs.filter(status=tab if tab in ("pending", "approved", "rejected") else "pending")
    counts = {s: IdentityVerification.objects.filter(status=s).count() for s in ("pending", "approved", "rejected")}
    return render(request, "verification/review_list.html", {"items": qs[:100], "tab": tab, "counts": counts})


@login_required
def review_detail(request, pk):
    _staff_only(request)
    v = get_object_or_404(IdentityVerification.objects.select_related("user"), pk=pk)
    steps = (v.liveness or {}).get("steps", [])
    confirmed = sum(1 for s in steps if s.get("confirmed"))
    return render(request, "verification/review_detail.html", {"v": v, "steps": steps, "confirmed": confirmed, "total": len(steps)})


@login_required
@require_POST
def review_action(request, pk):
    _staff_only(request)
    v = get_object_or_404(IdentityVerification.objects.select_related("user"), pk=pk)
    act, note = request.POST.get("action"), (request.POST.get("note") or "").strip()[:300]
    if act == "approve" and v.status == "pending":
        v.status = "approved"
        v.user.is_verified = True
        v.user.save(update_fields=["is_verified"])
        notify(v.user, request.user, "verification_approved", link="/verify/")
    elif act == "reject" and v.status == "pending":
        if not note:
            messages.error(request, _("Write a short reason so the user knows what to fix."))
            return redirect(v)
        v.status = "rejected"
        notify(v.user, request.user, "verification_rejected", link="/verify/", note=note)
    elif act == "revoke" and v.status == "approved":
        v.status = "rejected"
        v.user.is_verified = False
        v.user.save(update_fields=["is_verified"])
        notify(v.user, request.user, "verification_rejected", link="/verify/", note=note or "Badge removed")
    else:
        return redirect(v)
    v.reviewer, v.reviewed, v.review_note = request.user, timezone.now(), note
    v.save(update_fields=["status", "reviewer", "reviewed", "review_note"])
    if settings.VERIFICATION_PURGE_FILES:
        svc.purge_files(v)
    messages.success(request, _("Decision saved."))
    return redirect("verification:review_list")
