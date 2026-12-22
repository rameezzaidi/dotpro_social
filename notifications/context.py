def counters(request):
    """Navbar badges: unread notifications aur pending connection requests."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from network.models import Connection

    from .models import Notification

    return {
        "unread_notifications": Notification.objects.filter(recipient=user, is_read=False).count(),
        "pending_requests": Connection.objects.filter(receiver=user, status=Connection.PENDING).count(),
    }
