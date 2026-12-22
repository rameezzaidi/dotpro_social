from .models import Notification


def notify(recipient, actor, kind, post=None, link="", note=""):
    """Notification banata hai (apne aap ko nahi). Like par duplicate nahi banata."""
    if recipient.id == actor.id:
        return None
    if not kind.startswith("mod_"):
        from moderation.services import is_blocked_between

        if is_blocked_between(recipient, actor):  # blocked people never reach each other, not even by alerts
            return None
    if kind == "like":
        obj, _ = Notification.objects.get_or_create(
            recipient=recipient, actor=actor, kind=kind, post=post, defaults={"is_read": False}
        )
        return obj
    return Notification.objects.create(recipient=recipient, actor=actor, kind=kind, post=post, link=link, note=note[:120])
