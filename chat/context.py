def counters(request):
    """Navbar badge: unread messages."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from .services import unread_count

    return {"unread_messages": unread_count(user)}
