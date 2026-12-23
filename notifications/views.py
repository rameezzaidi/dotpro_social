from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .models import Notification


@login_required
def notification_list(request):
    qs = Notification.objects.filter(recipient=request.user).select_related("actor", "post")
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    items = list(page.object_list)
    unread_ids = [n.id for n in items if not n.is_read]
    for n in items:
        n.was_unread = not n.is_read
    if unread_ids:
        Notification.objects.filter(id__in=unread_ids).update(is_read=True)
    return render(request, "notifications/list.html", {"page": page, "items": items})


@login_required
@require_POST
def mark_all_read(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    return redirect("notifications:list")


@login_required
def poll(request):
    """Lightweight counters for the navbar badges (polled every ~25 s)."""
    from django.http import JsonResponse

    from network.models import Connection

    return JsonResponse({
        "notifications": Notification.objects.filter(recipient=request.user, is_read=False).count(),
        "requests": Connection.objects.filter(receiver=request.user, status=Connection.PENDING).count(),
    })
