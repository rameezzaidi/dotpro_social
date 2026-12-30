from datetime import timedelta

from django.conf import settings
from django.db.models import Count, OuterRef, Q, Subquery
from django.utils import timezone
from django.utils.translation import gettext as _

from network.services import connected_ids

from .models import Conversation, Message


def unread_count(user):
    return (
        Message.objects.filter(read=False)
        .filter(Q(conversation__user1=user) | Q(conversation__user2=user))
        .exclude(sender=user)
        .count()
    )


# ------------------------------------------------------------------ who may message whom
def is_pending_for(conv, user, connected=None):
    """A message request that `user` still has to accept (or ignore / block)."""
    if conv is None or conv.accepted or not conv.requester_id or conv.requester_id == user.id:
        return False
    connected = connected_ids(user) if connected is None else connected
    return conv.other(user).id not in connected


def box_of(conv, user, connected):
    """Which tab a conversation lives in for `user`: inbox | requests | archived | ignored."""
    if conv.is_archived_by(user):
        return "archived"
    if is_pending_for(conv, user, connected):
        return "ignored" if conv.ignored else "requests"
    return "inbox"


def permission(user, other):
    """-> (mode, error). mode: "inbox" (normal chat), "request" (goes to their message requests) or None (not allowed)."""
    from moderation.services import is_blocked_between

    if other.id == user.id:
        return None, _("You cannot message yourself.")
    if other.restriction in ("suspend", "ban") or is_blocked_between(user, other):
        return None, _("You cannot message this person.")
    connected = other.id in connected_ids(user)
    conv = Conversation.find(user, other)
    if conv and conv.accepted:  # an accepted conversation always continues, whatever the privacy setting
        return "inbox", None
    if connected:
        if other.message_privacy == "nobody":
            return None, _("%(n)s is not accepting new messages.") % {"n": other.first_name or other.full_name}
        return "inbox", None
    if conv and not conv.accepted:
        if conv.requester_id == user.id:
            sent = conv.messages.filter(sender=user).count()
            if sent >= settings.MESSAGE_REQUEST_LIMIT:
                return None, _("Your message request is waiting. You can write again once %(n)s accepts it.") % {"n": other.first_name or other.full_name}
            return "request", None
        return None, _("Accept the message request to reply.")
    if other.message_privacy == "connections":
        return None, _("%(n)s only accepts messages from connections.") % {"n": other.first_name or other.full_name}
    if other.message_privacy == "nobody":
        return None, _("%(n)s is not accepting new messages.") % {"n": other.first_name or other.full_name}
    return "request", None


def can_message(user, other):
    return permission(user, other)[0] is not None


def inbox_queryset(user):
    last = Message.objects.filter(conversation=OuterRef("pk")).order_by("-id")
    return (
        Conversation.objects.filter(Q(user1=user) | Q(user2=user))
        .filter(messages__isnull=False)
        .select_related("user1", "user2")
        .annotate(
            unread=Count("messages", filter=Q(messages__read=False) & ~Q(messages__sender=user), distinct=True),
            last_body=Subquery(last.values("body")[:1]),
            last_sender=Subquery(last.values("sender_id")[:1]),
            last_shared=Subquery(last.values("shared_post_id")[:1]),
            last_att=Subquery(last.values("attachment_kind")[:1]),
            last_lat=Subquery(last.values("lat")[:1]),
            last_at=Subquery(last.values("created")[:1]),
        )
        .order_by("-updated", "-id")
    )


# ------------------------------------------------------------------ sending
def send_message(sender, other, body="", post=None, attachment=None, location=None):
    """Creates the message. A first message from a non-connection opens a *message request*.
    New messages bring an archived conversation back, and may trigger the recipient's auto-reply."""
    conv = Conversation.find(sender, other)
    connected = other.id in connected_ids(sender)
    if conv is None:
        u1, u2 = Conversation.pair(sender, other)
        conv = Conversation(user1=u1, user2=u2)
        if not connected:
            conv.accepted, conv.requester = False, sender
        conv.save()
    extra = {}
    if attachment is not None:     # a chat.attachments.Checked
        extra = {"attachment": attachment.file, "attachment_name": attachment.name, "attachment_kind": attachment.kind, "attachment_size": attachment.size}
    if location is not None:       # (lat, lng, label)
        extra.update({"lat": location[0], "lng": location[1], "place": (location[2] or "")[:120]})
    msg = Message.objects.create(conversation=conv, sender=sender, body=body, shared_post=post, **extra)
    field = "archived1" if conv.user1_id == other.id else "archived2"
    Conversation.objects.filter(pk=conv.pk).update(updated=timezone.now(), **{field: False})
    if connected or conv.accepted:
        maybe_auto_reply(conv, sender, other)
    return msg


def maybe_auto_reply(conv, sender, recipient):
    """If the recipient switched auto-reply on, answer once per conversation per cooldown (never to a request, never to an auto-reply)."""
    text = (recipient.auto_reply_text or "").strip()
    if not (recipient.auto_reply_enabled and text) or sender.id == recipient.id:
        return None
    now = timezone.now()
    mine = Message.objects.filter(conversation=conv, sender=recipient)
    if mine.filter(is_auto=True, created__gte=now - timedelta(hours=settings.AUTO_REPLY_COOLDOWN_HOURS)).exists():
        return None
    if mine.filter(is_auto=False, created__gte=now - timedelta(minutes=30)).exists():  # they are here and answering themselves
        return None
    return Message.objects.create(conversation=conv, sender=recipient, body=text, is_auto=True)


def receipts_on(user, other):
    """Read receipts work both ways: if either person turned them off, nobody sees 'Seen'."""
    return bool(user.show_read_receipts and other.show_read_receipts)
