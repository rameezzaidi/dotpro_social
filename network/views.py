from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.models import User
from core.utils import safe_redirect
from notifications.services import notify

from .models import Connection
from .services import connections_qs, find_connection, suggestions


@login_required
def index(request):
    user = request.user
    received = Connection.objects.filter(receiver=user, status=Connection.PENDING).select_related("sender")
    sent = Connection.objects.filter(sender=user, status=Connection.PENDING).select_related("receiver")
    my_connections = []
    for c in connections_qs(user).select_related("sender", "receiver"):
        my_connections.append((c.receiver if c.sender_id == user.id else c.sender, c))
    return render(
        request,
        "network/index.html",
        {"received": received, "sent": sent, "my_connections": my_connections, "suggested": suggestions(user, 8)},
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
