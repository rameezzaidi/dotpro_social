import datetime as dt

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.formats import date_format
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.models import User
from core.utils import safe_redirect
from notifications.services import notify

from . import birthdays
from .models import Birthday, BirthdayWish, Connection
from .services import connections_qs, find_connection, skill_matches, suggestions


@login_required
def index(request):
    user = request.user
    received = Connection.objects.filter(receiver=user, status=Connection.PENDING).select_related("sender")
    sent = Connection.objects.filter(sender=user, status=Connection.PENDING).select_related("receiver")
    my_connections = []
    for c in connections_qs(user).select_related("sender", "receiver"):
        my_connections.append((c.receiver if c.sender_id == user.id else c.sender, c))
    matched = skill_matches(user, 24)
    shown = {p.id for p in matched}
    return render(
        request,
        "network/index.html",
        {"received": received, "sent": sent, "my_connections": my_connections, "matched": matched,
         "has_skills": user.skills.exists(), "suggested": [p for p in suggestions(user, 32) if p.id not in shown][:8]},
    )


@login_required
@require_POST
def connect(request, user_id):
    other = get_object_or_404(User, pk=user_id, is_active=True)
    if other.id == request.user.id:
        messages.error(request, _("You cannot connect with yourself."))
        return safe_redirect(request, "network:index")
    from moderation.services import is_blocked_between

    if is_blocked_between(request.user, other) or other.restriction in ("suspend", "ban"):
        messages.error(request, _("You cannot connect with this person."))
        return safe_redirect(request, "network:index")
    existing = find_connection(request.user, other)
    if existing:
        if existing.status == Connection.PENDING and existing.receiver_id == request.user.id:
            # samne wale ne pehle hi request bheji thi -> seedha accept
            existing.status = Connection.ACCEPTED
            existing.responded = timezone.now()
            existing.save()
            notify(other, request.user, "connection_accepted")
            messages.success(request, _("You are now connected with %(name)s.") % {"name": other.full_name})
        else:
            messages.info(request, _("A request already exists."))
        return safe_redirect(request, "network:index")
    Connection.objects.create(sender=request.user, receiver=other)
    notify(other, request.user, "connection_request")
    messages.success(request, _("Connection request sent to %(name)s.") % {"name": other.full_name})
    return safe_redirect(request, "network:index")


@login_required
@require_POST
def respond(request, pk, action):
    conn = get_object_or_404(Connection, pk=pk, receiver=request.user, status=Connection.PENDING)
    if action == "accept":
        conn.status = Connection.ACCEPTED
        conn.responded = timezone.now()
        conn.save()
        notify(conn.sender, request.user, "connection_accepted")
        messages.success(request, _("You accepted %(name)s's request.") % {"name": conn.sender.full_name})
    elif action == "ignore":
        conn.delete()
        messages.info(request, _("Request ignored."))
    else:
        messages.error(request, _("Invalid action."))
    return safe_redirect(request, "network:index")


@login_required
@require_POST
def withdraw(request, pk):
    conn = get_object_or_404(Connection, pk=pk, sender=request.user, status=Connection.PENDING)
    conn.delete()
    messages.info(request, _("Request withdrawn."))
    return safe_redirect(request, "network:index")


@login_required
@require_POST
def remove(request, user_id):
    other = get_object_or_404(User, pk=user_id)
    conn = find_connection(request.user, other)
    if conn and conn.status == Connection.ACCEPTED:
        conn.delete()
        messages.info(request, _("%(name)s was removed from your connections.") % {"name": other.full_name})
    return safe_redirect(request, "network:index")


@login_required
def birthday_page(request):
    user = request.user
    everyone = birthdays.upcoming(user, days=30)
    return render(request, "network/birthdays.html", {
        "mine": birthdays.birthday_of(user),
        "todays": [b for b in everyone if b.is_today],
        "later": [b for b in everyone if not b.is_today],
        "wishes": birthdays.my_wishes(user),
        "my_day": birthdays.is_birthday(user),
        "months": [(i, date_format(dt.date(2000, i, 1), "F")) for i in range(1, 13)],
        "days": range(1, 32),
    })


@login_required
@require_POST
def birthday_save(request):
    if request.POST.get("remove"):
        Birthday.objects.filter(user=request.user).delete()
        messages.info(request, _("Your birthday was removed."))
        return redirect("network:birthdays")
    try:
        day, month = int(request.POST.get("day", "")), int(request.POST.get("month", ""))
        dt.date(2000, month, day)  # 2000 is a leap year, so 29 February is accepted
    except ValueError:
        messages.error(request, _("Please choose a real date."))
        return redirect("network:birthdays")
    visibility = request.POST.get("visibility")
    if visibility not in dict(Birthday.VISIBILITY):
        visibility = "connections"
    try:
        with transaction.atomic():
            Birthday.objects.update_or_create(user=request.user, defaults={"day": day, "month": month, "visibility": visibility})
    except DatabaseError:  # the live database has not been updated yet
        messages.error(request, _("Birthdays are not switched on yet. Please try again later."))
        return redirect("network:birthdays")
    messages.success(request, _("Birthday saved."))
    return redirect("network:birthdays")


@login_required
@require_POST
def birthday_wish(request, user_id):
    other = get_object_or_404(User, pk=user_id, is_active=True)
    if not birthdays.wish_target(request.user, other):
        messages.error(request, _("You can send a wish to a connection only on their birthday."))
        return safe_redirect(request, "network:birthdays")
    text = request.POST.get("message", "").strip()[:300] or _("Happy birthday! Have a wonderful year.")
    _wish, created = BirthdayWish.objects.get_or_create(
        sender=request.user, recipient=other, year=birthdays.local_today(other).year, defaults={"message": text})
    if created:
        notify(other, request.user, "birthday_wish", link=reverse("network:birthdays"), note=text[:100])
        messages.success(request, _("Your wish was sent to %(name)s.") % {"name": other.full_name})
    else:
        messages.info(request, _("You already sent a wish this year."))
    return safe_redirect(request, "network:birthdays")
