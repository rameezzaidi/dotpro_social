from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from creator import services as wallet

from . import services
from .forms import BookingForm, MentorForm
from .models import Booking, MentorProfile

User = get_user_model()


def _guard(request, fn, *args, ok=None):
    try:
        fn(*args)
        if ok:
            messages.success(request, ok)
        return True
    except services.MentorError as e:
        messages.error(request, str(e))
        return False


@login_required
def mentors(request):
    q = (request.GET.get("q") or "").strip()
    qs = MentorProfile.objects.filter(active=True, user__is_active=True).exclude(user__restriction__in=("suspend", "ban")).select_related("user")
    if q:
        qs = qs.filter(Q(topics__icontains=q) | Q(headline__icontains=q) | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q))
    from moderation.services import users_for  # noqa: F401  (keeps blocked members out below)
    from moderation.models import UserBlock

    blocked = set(UserBlock.objects.filter(blocker=request.user).values_list("blocked_id", flat=True)) | set(UserBlock.objects.filter(blocked=request.user).values_list("blocker_id", flat=True))
    rows = [m for m in qs[:60] if m.user_id not in blocked and m.user_id != request.user.id]
    return render(request, "mentor/list.html", {"rows": rows, "q": q, "mine": MentorProfile.objects.filter(user=request.user).first()})


@login_required
def me(request):
    inst = MentorProfile.objects.filter(user=request.user).first()
    form = MentorForm(request.POST or None, instance=inst)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.user = request.user
        obj.save()
        messages.success(request, _("Mentor profile saved."))
        return redirect("mentor:detail", user_id=request.user.pk)
    return render(request, "mentor/me.html", {"form": form})


@login_required
def detail(request, user_id):
    mp = get_object_or_404(MentorProfile.objects.select_related("user"), user_id=user_id)
    from moderation.services import is_blocked_between

    if mp.user_id != request.user.id and (is_blocked_between(request.user, mp.user) or mp.user.restriction in ("suspend", "ban")):
        raise Http404
    form = None
    if mp.user_id != request.user.id and mp.active:
        form = BookingForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            try:
                b = services.request_session(mp, request.user, form.cleaned_data["topic"], form.cleaned_data["message"], form.cleaned_data["when"])
                messages.success(request, _("Request sent. Your fee is held safely in escrow until the session is done."))
                return redirect(b)
            except services.MentorError as e:
                messages.error(request, str(e))
    reviews = Booking.objects.filter(mentor=mp.user, status="completed", rating__isnull=False).select_related("mentee")[:8]
    avg, n = mp.rating()
    return render(request, "mentor/detail.html", {"mp": mp, "form": form, "reviews": reviews, "avg": avg, "n": n, "balance": wallet.wallet_for(request.user).balance})


@login_required
def bookings(request):
    services.settle_overdue()
    mine = Booking.objects.filter(Q(mentee=request.user) | Q(mentor=request.user)).select_related("mentor", "mentee")
    return render(request, "mentor/bookings.html", {"rows": mine})


@login_required
def booking(request, pk):
    b = get_object_or_404(Booking.objects.select_related("mentor", "mentee"), pk=pk)
    if request.user.id not in (b.mentor_id, b.mentee_id):
        raise Http404
    services.settle_overdue()
    b.refresh_from_db()
    return render(request, "mentor/booking.html", {"b": b, "is_mentor": b.mentor_id == request.user.id})


def _act(request, pk, fn, ok):
    b = get_object_or_404(Booking, pk=pk)
    if request.user.id not in (b.mentor_id, b.mentee_id):
        raise Http404
    return b, _guard(request, fn, b, request.user, ok=ok)


@login_required
@require_POST
def b_accept(request, pk):
    b = get_object_or_404(Booking, pk=pk)
    if b.mentor_id != request.user.id:
        raise Http404
    _guard(request, services.accept, b, request.user, request.POST.get("meeting_link", ""), ok=_("Session confirmed."))
    return redirect(b)


@login_required
@require_POST
def b_decline(request, pk):
    b, _ok = _act(request, pk, services.decline, _("Declined. The mentee was refunded."))
    return redirect(b)


@login_required
@require_POST
def b_cancel(request, pk):
    b, _ok = _act(request, pk, services.cancel, _("Cancelled and refunded."))
    return redirect(b)


@login_required
@require_POST
def b_complete(request, pk):
    b, _ok = _act(request, pk, services.complete, _("Thank you. The mentor has been paid."))
    return redirect(b)


@login_required
@require_POST
def b_dispute(request, pk):
    b = get_object_or_404(Booking, pk=pk)
    if request.user.id not in (b.mentor_id, b.mentee_id):
        raise Http404
    _guard(request, services.dispute, b, request.user, request.POST.get("reason", ""), ok=_("Dispute opened. ProNet staff will review it."))
    return redirect(b)


@login_required
@require_POST
def b_rate(request, pk):
    b = get_object_or_404(Booking, pk=pk)
    if b.mentee_id != request.user.id:
        raise Http404
    try:
        services.rate(b, request.user, int(request.POST.get("rating", "0") or 0), request.POST.get("review", ""))
        messages.success(request, _("Thanks for your feedback."))
    except (services.MentorError, ValueError) as e:
        messages.error(request, str(e) or _("Not allowed."))
    return redirect(b)
