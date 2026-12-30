from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from core.utils import safe_next
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from feed.models import Post
from moderation.services import blocked_pair_ids, is_blocked_between
from network.services import connected_ids
from notifications.services import notify

from . import attachments
from .models import Conversation, Message
from .services import box_of, inbox_queryset, is_pending_for, permission, receipts_on, send_message, unread_count

BOXES = ("inbox", "requests", "archived")


def _inbox_context(user, active=None, box=None):
    hidden = blocked_pair_ids(user)
    connected = connected_ids(user)
    convs = []
    for c in inbox_queryset(user)[:300]:
        c.other_user = c.user2 if c.user1_id == user.id else c.user1
        if c.other_user.id in hidden:
            continue
        c.box = box_of(c, user, connected)
        convs.append(c)
    counts = {b: sum(1 for c in convs if c.box == b) for b in BOXES}
    counts["requests_unread"] = sum(1 for c in convs if c.box == "requests" and c.unread)
    box = box if box in BOXES else "inbox"
    chatted = {c.other_user.id for c in convs}
    starters = []
    if box == "inbox":
        starters = User.objects.filter(id__in=connected - chatted - hidden, is_active=True).order_by("first_name", "last_name")[:12]
    return {"convs": [c for c in convs if c.box == box], "starters": starters, "active": active, "box": box, "box_counts": counts}


@login_required
def inbox(request):
    return render(request, "chat/inbox.html", _inbox_context(request.user, box=request.GET.get("box")))


@login_required
def thread(request, user_id):
    other = get_object_or_404(User, pk=user_id, is_active=True)
    me = request.user
    if other.id == me.id:
        return redirect("chat:inbox")
    if is_blocked_between(me, other):
        raise Http404
    conv = Conversation.find(me, other)
    connected = connected_ids(me)
    mode, error = permission(me, other)
    pending = is_pending_for(conv, me, connected) if conv else False
    if not conv and mode is None:
        messages.error(request, error)
        return redirect("chat:inbox")
    msgs = []
    if conv:
        if not pending:  # opening a request must not tell the sender "Seen"
            Message.objects.filter(conversation=conv, read=False).exclude(sender=me).update(read=True)
        msgs = list(conv.messages.select_related("sender", "shared_post__author").order_by("-id")[:200])[::-1]
    box = box_of(conv, me, connected) if conv else "inbox"
    ctx = _inbox_context(me, active=other, box="requests" if box == "ignored" else box)
    ctx.update({
        "other": other, "chat_messages": msgs, "can_send": mode is not None and not pending, "mode": mode, "send_error": error,
        "pending": pending, "hide_att": pending, "archived": bool(conv and conv.is_archived_by(me)), "receipts": receipts_on(me, other),
        "waiting": bool(conv and not conv.accepted and conv.requester_id == me.id and other.id not in connected),
        "last_id": msgs[-1].id if msgs else 0,
    })
    return render(request, "chat/thread.html", ctx)


def _render_messages(request, msgs, other=None):
    receipts = receipts_on(request.user, other) if other else True
    hide_att = False
    if other is not None:   # files from someone whose message request is still waiting stay hidden until you accept
        conv = Conversation.find(request.user, other)
        hide_att = bool(conv and is_pending_for(conv, request.user))
    return render_to_string("chat/_messages.html", {"chat_messages": msgs, "user": request.user, "receipts": receipts, "hide_att": hide_att}, request=request)


@login_required
@require_POST
def send(request, user_id):
    other = get_object_or_404(User, pk=user_id, is_active=True)
    ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    body = (request.POST.get("body") or "").strip()[:2000]
    mode, error = permission(request.user, other)
    if mode is None:
        if ajax:
            return JsonResponse({"error": error}, status=403)
        messages.error(request, error)
        return redirect("chat:thread", user_id=other.id)
    try:
        att = attachments.check(request.FILES.get("file"))
    except attachments.AttachmentError as e:
        if ajax:
            return JsonResponse({"error": str(e)}, status=400)
        messages.error(request, str(e))
        return redirect("chat:thread", user_id=other.id)
    if not body and att is None:
        if ajax:
            return JsonResponse({"error": _("A message cannot be empty.")}, status=400)
        return redirect("chat:thread", user_id=other.id)
    msg = send_message(request.user, other, body, attachment=att)
    if ajax:
        new = list(Message.objects.filter(conversation=msg.conversation, id__gte=msg.id).select_related("sender", "shared_post__author"))
        extra = {"request_sent": mode == "request"}
        return JsonResponse({"html": _render_messages(request, new, other), "last_id": new[-1].id, **extra})
    return redirect("chat:thread", user_id=other.id)


@login_required
@require_POST
def send_location(request, user_id):
    """Share the current location (a map pin) in the chat."""
    from decimal import Decimal, InvalidOperation

    other = get_object_or_404(User, pk=user_id, is_active=True)
    mode, error = permission(request.user, other)
    if mode is None:
        return JsonResponse({"error": error}, status=403)
    try:
        lat = Decimal(request.POST.get("lat", "")).quantize(Decimal("0.00001"))
        lng = Decimal(request.POST.get("lng", "")).quantize(Decimal("0.00001"))
    except (InvalidOperation, ValueError):
        return JsonResponse({"error": _("Could not read your location.")}, status=400)
    if not (Decimal("-90") <= lat <= Decimal("90") and Decimal("-180") <= lng <= Decimal("180")):
        return JsonResponse({"error": _("Could not read your location.")}, status=400)
    label = (request.POST.get("label") or "").strip()[:120]
    msg = send_message(request.user, other, "", location=(lat, lng, label))
    new = list(Message.objects.filter(conversation=msg.conversation, id__gte=msg.id).select_related("sender", "shared_post__author"))
    return JsonResponse({"html": _render_messages(request, new, other), "last_id": new[-1].id, "request_sent": mode == "request"})


@login_required
@require_GET
def poll(request, user_id):
    """Naye messages (after=<last id>) HTML me; unhein read mark kar deta hai."""
    other = get_object_or_404(User, pk=user_id, is_active=True)
    conv = Conversation.find(request.user, other)
    if not conv or is_blocked_between(request.user, other):
        return JsonResponse({"html": "", "last_id": 0, "count": 0, "seen_upto": 0})
    try:
        after = int(request.GET.get("after", 0))
    except ValueError:
        after = 0
    pending = is_pending_for(conv, request.user)
    new = list(conv.messages.filter(id__gt=after).select_related("sender", "shared_post__author"))
    if not pending:
        Message.objects.filter(conversation=conv, read=False).exclude(sender=request.user).update(read=True)
    last_seen = 0
    if receipts_on(request.user, other):
        last_seen = conv.messages.filter(sender=request.user, read=True).order_by("-id").values_list("id", flat=True).first() or 0
    return JsonResponse(
        {
            "html": _render_messages(request, new, other) if new else "",
            "last_id": new[-1].id if new else after,
            "count": len(new),
            "seen_upto": last_seen,
        }
    )


def _conv_or_404(request, user_id):
    other = get_object_or_404(User, pk=user_id, is_active=True)
    conv = Conversation.find(request.user, other)
    if not conv:
        raise Http404
    return conv, other


@login_required
@require_POST
def accept(request, user_id):
    conv, other = _conv_or_404(request, user_id)
    if is_pending_for(conv, request.user):
        conv.accepted, conv.ignored = True, False
        conv.save(update_fields=["accepted", "ignored"])
        Message.objects.filter(conversation=conv, read=False).exclude(sender=request.user).update(read=True)
        messages.success(request, _("Request accepted. You can reply now."))
    return redirect("chat:thread", user_id=other.id)


@login_required
@require_POST
def ignore(request, user_id):
    conv, other = _conv_or_404(request, user_id)
    if is_pending_for(conv, request.user):
        conv.ignored = True
        conv.save(update_fields=["ignored"])
        messages.info(request, _("Request ignored. They are not told."))
    return redirect("/messages/?box=requests")


@login_required
@require_POST
def archive(request, user_id):
    conv, other = _conv_or_404(request, user_id)
    value = request.POST.get("action") != "unarchive"
    conv.set_archived(request.user, value)
    messages.success(request, _("Conversation archived.") if value else _("Conversation moved back to your inbox."))
    return redirect("/messages/?box=archived" if value else "chat:inbox")


@login_required
@require_GET
def unread(request):
    return JsonResponse({"count": unread_count(request.user)})


@login_required
@require_GET
def share_targets(request):
    """Share dialog ke liye connections ki list (HTML fragment)."""
    people = User.objects.filter(id__in=connected_ids(request.user), is_active=True).order_by("first_name", "last_name")
    return render(request, "chat/_share_targets.html", {"people": people})


@login_required
@require_POST
def share(request, post_id):
    """Post ko ek ya zyada connections ko message me bhejna."""
    post = get_object_or_404(Post, pk=post_id)
    if post.is_repost and post.shared_from_id:
        post = post.shared_from
    ids = {int(i) for i in request.POST.getlist("to") if i.isdigit()}
    ids &= connected_ids(request.user)
    note = (request.POST.get("note") or "").strip()[:500]
    if not ids:
        messages.error(request, _("Choose at least one connection."))
        return redirect(safe_next(request, post.get_absolute_url()))
    for other in User.objects.filter(id__in=ids, is_active=True):
        send_message(request.user, other, note, post=post)
    notify(post.author, request.user, "share", post=post)
    messages.success(request, _("Post sent to %(n)d connection(s).") % {"n": len(ids)})
    return redirect(safe_next(request, post.get_absolute_url()))


# ------------------------------------------------------------------ floating chat dock (mini windows on every page)
@login_required
@require_GET
def dock_list(request):
    ctx = _inbox_context(request.user, box="inbox")
    reqs = _inbox_context(request.user, box="requests")["convs"]
    ctx["request_count"] = len(reqs)
    return JsonResponse({"html": render_to_string("chat/_dock_list.html", ctx, request=request), "unread": unread_count(request.user), "requests": len(reqs)})


@login_required
@require_GET
def dock_thread(request, user_id):
    other = get_object_or_404(User, pk=user_id, is_active=True)
    me = request.user
    if other.id == me.id or is_blocked_between(me, other):
        raise Http404
    conv = Conversation.find(me, other)
    connected = connected_ids(me)
    mode, error = permission(me, other)
    pending = is_pending_for(conv, me, connected) if conv else False
    msgs = []
    if conv:
        if not pending:
            Message.objects.filter(conversation=conv, read=False).exclude(sender=me).update(read=True)
        msgs = list(conv.messages.select_related("sender", "shared_post__author").order_by("-id")[:40])[::-1]
    waiting = bool(conv and not conv.accepted and conv.requester_id == me.id and other.id not in connected)
    can_send = mode is not None and not pending
    return JsonResponse({
        "name": other.full_name, "headline": other.headline or "", "profile": other.get_absolute_url(), "full": reverse("chat:thread", args=[other.id]),
        "initials": other.initials, "color": other.avatar_color, "avatar": other.avatar.url if other.avatar else "",
        "html": _render_messages(request, msgs, other) if msgs else "", "last_id": msgs[-1].id if msgs else 0,
        "can_send": can_send, "pending": pending, "hide_att": pending, "waiting": waiting, "error": "" if can_send or pending else (error or ""),
        "send_url": reverse("chat:send", args=[other.id]), "poll_url": reverse("chat:poll", args=[other.id]),
        "request": mode == "request",
    })


@login_required
@require_GET
def attachment(request, pk):
    """Opens a chat file. Only the two people in the conversation can; photos show inline, everything else downloads."""
    from django.http import FileResponse
    from django.utils.encoding import escape_uri_path  # noqa: F401

    msg = get_object_or_404(Message.objects.select_related("conversation"), pk=pk)
    conv = msg.conversation
    if request.user.id not in (conv.user1_id, conv.user2_id) or not msg.attachment:
        raise Http404
    if msg.sender_id != request.user.id and is_pending_for(conv, request.user):
        raise Http404
    try:
        fh = msg.attachment.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404
    ctype = attachments.content_type(msg.attachment.name) if msg.attachment_kind == "image" else None
    if ctype:
        resp = FileResponse(fh, content_type=ctype)
        resp["Content-Disposition"] = "inline"
    else:
        resp = FileResponse(fh, as_attachment=True, filename=msg.attachment_name or "file", content_type="application/octet-stream")
    resp["Cache-Control"] = "private, max-age=3600"
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return resp
