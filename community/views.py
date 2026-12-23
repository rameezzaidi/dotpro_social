from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from careers.models import Company
from feed.forms import CommentForm, PostForm
from feed.models import Comment, Like, Post, PostView
from feed.services import attach_extras, daily_series, feed_queryset, record_impressions
from network.services import attach_relations
from notifications.services import notify

from .forms import AddAdminForm, GroupForm, MessageForm
from .models import FollowEvent, Group, GroupMember, PageMessage, PageThread, PageVisit

User = get_user_model()


# =============================================================== PAGE: inbox
def _managed_page(request, slug):
    c = get_object_or_404(Company, slug=slug)
    if not c.can_manage(request.user):
        raise Http404
    return c


@login_required
def page_message_user(request, slug):
    """User ki taraf se: page ko message (apna thread)."""
    c = get_object_or_404(Company, slug=slug)
    if c.can_manage(request.user):
        messages.info(request, _("You manage this page. Use the page inbox."))
        return redirect("community:page_inbox", slug=c.slug)
    thread, _c = PageThread.objects.get_or_create(company=c, user=request.user)
    if request.method == "POST":
        form = MessageForm(request.POST)
        if form.is_valid():
            PageMessage.objects.create(thread=thread, sender=request.user, from_page=False, body=form.cleaned_data["body"])
            thread.admin_unread, thread.updated = True, timezone.now()
            thread.save(update_fields=["admin_unread", "updated"])
            for admin in User.objects.filter(Q(pk__in=c.manager_ids())):
                notify(admin, request.user, "page_message", link=f"/pages/{c.slug}/inbox/{thread.pk}/", note=c.name)
            return redirect("community:page_message_user", slug=c.slug)
    else:
        form = MessageForm()
    if thread.user_unread:
        thread.user_unread = False
        thread.save(update_fields=["user_unread"])
    return render(request, "community/page_chat.html", {
        "c": c, "thread": thread, "msgs": thread.messages.select_related("sender"), "form": form, "as_user": True,
    })


@login_required
def page_inbox(request, slug, thread_id=None):
    c = _managed_page(request, slug)
    threads = list(c.threads.select_related("user").annotate(n=Count("messages")).filter(n__gt=0).order_by("-admin_unread", "-updated")[:100])
    current, form = None, None
    if not thread_id and threads:
        return redirect("community:page_inbox_thread", slug=c.slug, thread_id=threads[0].pk)
    if thread_id:
        current = get_object_or_404(PageThread, pk=thread_id, company=c)
        if request.method == "POST":
            form = MessageForm(request.POST)
            if form.is_valid():
                PageMessage.objects.create(thread=current, sender=request.user, from_page=True, body=form.cleaned_data["body"])
                current.user_unread, current.updated = True, timezone.now()
                current.save(update_fields=["user_unread", "updated"])
                notify(current.user, request.user, "page_reply", link=f"/pages/{c.slug}/message/", note=c.name)
                return redirect("community:page_inbox_thread", slug=c.slug, thread_id=current.pk)
        else:
            form = MessageForm()
        if current.admin_unread:
            current.admin_unread = False
            current.save(update_fields=["admin_unread"])
    return render(request, "community/page_inbox.html", {
        "c": c, "threads": threads, "current": current, "form": form,
        "msgs": current.messages.select_related("sender") if current else [],
        "unread": sum(1 for t in threads if t.admin_unread),
    })


# =============================================================== PAGE: admins
@login_required
def page_admins(request, slug):
    c = get_object_or_404(Company, slug=slug)
    if c.owner_id != request.user.id:  # sirf owner admins badal sakta hai
        raise Http404
    form = AddAdminForm(request.POST or None)
    if request.method == "POST":
        if "remove" in request.POST:
            c.admins.remove(*c.admins.filter(pk=request.POST.get("remove")))
            messages.success(request, _("Admin removed."))
            return redirect("community:page_admins", slug=c.slug)
        if form.is_valid():
            u = User.objects.filter(email__iexact=form.cleaned_data["email"], is_active=True).first()
            if not u:
                form.add_error("email", _("No ProNet member with this email."))
            elif u.id == c.owner_id:
                form.add_error("email", _("This person already owns the page."))
            else:
                c.admins.add(u)
                messages.success(request, _("%(n)s can now manage this page.") % {"n": u.full_name})
                return redirect("community:page_admins", slug=c.slug)
    return render(request, "community/page_admins.html", {"c": c, "form": form, "admins": c.admins.all()})


# =============================================================== PAGE: analytics
@login_required
def page_analytics(request, slug):
    from feed.views import _metrics

    c = _managed_page(request, slug)
    days = 30
    since = timezone.now() - timedelta(days=days)
    posts = Post.objects.filter(company=c)
    m, views = _metrics(posts, since)
    visits = PageVisit.objects.filter(company=c, created__gte=since)
    follows = FollowEvent.objects.filter(company=c, followed=True, created__gte=since)
    m.update({
        "followers": c.followers.count(),
        "new_followers": follows.count(),
        "visits": visits.count(),
        "visitors": visits.values("viewer").distinct().count(),
        "posts": posts.filter(created__gte=since).count(),
        "messages": PageMessage.objects.filter(thread__company=c, from_page=False, created__gte=since).count(),
        "inbox_unread": c.threads.filter(admin_unread=True).count(),
    })
    top = attach_extras(list(feed_queryset().filter(company=c).annotate(
        score=Count("likes", distinct=True) + Count("comments", distinct=True)).order_by("-score", "-created")[:8]), request.user)
    fol = c.followers.all()
    countries = list(fol.exclude(country="").values("country").annotate(n=Count("id")).order_by("-n")[:6])
    from accounts.models import Skill

    skills = list(Skill.objects.filter(user__in=fol).values("name").annotate(n=Count("id")).order_by("-n")[:8])
    return render(request, "community/page_analytics.html", {
        "c": c, "m": m, "days": days,
        "views_series": daily_series(views, 14),
        "visit_series": daily_series(PageVisit.objects.filter(company=c), 14),
        "follow_series": daily_series(FollowEvent.objects.filter(company=c, followed=True), 14),
        "top_posts": top, "countries": countries, "skills": skills,
    })


# =============================================================== GROUPS
@login_required
def group_list(request):
    q = request.GET.get("q", "").strip()
    mine_ids = list(GroupMember.objects.filter(user=request.user, status="active").values_list("group_id", flat=True))
    mine = Group.objects.filter(id__in=mine_ids).annotate(n=Count("members", filter=Q(members__status="active")))
    qs = Group.objects.exclude(id__in=mine_ids).annotate(n=Count("members", filter=Q(members__status="active"))).order_by("-n", "-created")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(description__icontains=q))
    pending = set(GroupMember.objects.filter(user=request.user, status="pending").values_list("group_id", flat=True))
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    for g in page.object_list:
        g.pending = g.id in pending
    return render(request, "community/group_list.html", {"mine": mine, "page": page, "q": q})


@login_required
def group_create(request):
    form = GroupForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        g = form.save(commit=False)
        g.creator = request.user
        g.save()
        GroupMember.objects.create(group=g, user=request.user, role="admin", status="active")
        messages.success(request, _("Group created."))
        return redirect(g)
    return render(request, "careers/form.html", {"form": form, "title": _("Create a group"), "back": "community:groups", "icon": "users", "multipart": True})


@login_required
def group_edit(request, slug):
    g = get_object_or_404(Group, slug=slug)
    if not g.is_admin(request.user):
        raise Http404
    form = GroupForm(request.POST or None, request.FILES or None, instance=g)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect(g)
    return render(request, "careers/form.html", {"form": form, "title": _("Edit group"), "back": "community:groups", "icon": "users", "multipart": True})


@login_required
def group_detail(request, slug):
    g = get_object_or_404(Group.objects.select_related("creator"), slug=slug)
    me = g.membership(request.user)
    member = bool(me and me.status == "active")
    admin = bool(member and me.role == "admin")
    can_see = g.privacy == "public" or member
    ctx = {
        "g": g, "me": me, "member": member, "is_admin": admin, "can_see": can_see,
        "count": g.members.filter(status="active").count(), "pending_me": bool(me and me.status == "pending"),
    }
    if can_see:
        ctx["live_sessions"] = list(g.live_sessions.filter(status__in=["live", "scheduled"]).select_related("host").order_by("status", "scheduled_at")[:5]) if member else []
        posts = attach_extras(list(feed_queryset().filter(group=g)[:20]), request.user)
        record_impressions(posts, request.user)
        ctx.update({
            "posts": posts, "comment_form": CommentForm(), "post_form": PostForm() if member else None,
            "members": g.members.filter(status="active").select_related("user").order_by("-role", "joined")[:8],
        })
    if admin:
        ctx["pending"] = g.members.filter(status="pending").select_related("user")
    return render(request, "community/group_detail.html", ctx)


@login_required
@require_POST
def group_join(request, slug):
    g = get_object_or_404(Group, slug=slug)
    me = g.membership(request.user)
    if me:  # already active/pending
        if me.status == "pending":
            me.delete()
            messages.info(request, _("Join request cancelled."))
        return redirect(g)
    if g.privacy == "public":
        GroupMember.objects.create(group=g, user=request.user, status="active")
        messages.success(request, _("You joined the group."))
    else:
        GroupMember.objects.create(group=g, user=request.user, status="pending")
        for a in User.objects.filter(group_memberships__group=g, group_memberships__role="admin", group_memberships__status="active"):
            notify(a, request.user, "group_request", link=g.get_absolute_url(), note=g.name)
        messages.success(request, _("Request sent. A group admin will review it."))
    return redirect(g)


@login_required
@require_POST
def group_leave(request, slug):
    g = get_object_or_404(Group, slug=slug)
    me = g.membership(request.user)
    if me and me.status == "active":
        if me.role == "admin" and not g.members.filter(role="admin", status="active").exclude(pk=me.pk).exists():
            messages.error(request, _("You are the only admin. Make someone else admin before leaving."))
            return redirect(g)
        me.delete()
        messages.info(request, _("You left the group."))
    return redirect("community:groups")


@login_required
@require_POST
def group_post(request, slug):
    g = get_object_or_404(Group, slug=slug)
    if not g.is_member(request.user):
        raise Http404
    form = PostForm(request.POST, request.FILES)
    if form.is_valid():
        p = form.save(commit=False)
        p.author, p.group = request.user, g
        p.save()
        form.save_media(p)
        for a in User.objects.filter(group_memberships__group=g, group_memberships__role="admin", group_memberships__status="active").exclude(pk=request.user.pk):
            notify(a, request.user, "group_post", post=p, note=g.name)
    else:
        for errs in form.errors.values():
            for e in errs:
                messages.error(request, e)
    return redirect(g)


@login_required
@require_POST
def group_member_action(request, slug, member_id):
    g = get_object_or_404(Group, slug=slug)
    if not g.is_admin(request.user):
        raise Http404
    m = get_object_or_404(GroupMember, pk=member_id, group=g)
    act = request.POST.get("action")
    if act == "approve" and m.status == "pending":
        m.status = "active"
        m.save(update_fields=["status"])
        notify(m.user, request.user, "group_approved", link=g.get_absolute_url(), note=g.name)
    elif act in ("decline", "remove") and m.user_id != request.user.id:
        m.delete()
    elif act == "make_admin" and m.status == "active":
        m.role = "admin"
        m.save(update_fields=["role"])
    return redirect("community:group_members", slug=g.slug)


@login_required
def group_members(request, slug):
    g = get_object_or_404(Group, slug=slug)
    me = g.membership(request.user)
    member = bool(me and me.status == "active")
    if g.privacy == "private" and not member:
        raise Http404
    rows = list(g.members.filter(status="active").select_related("user").order_by("-role", "joined"))
    people = attach_relations(request.user, [r.user for r in rows])
    for r, p in zip(rows, people):
        r.person = p
    return render(request, "community/group_members.html", {
        "g": g, "rows": rows, "is_admin": g.is_admin(request.user),
        "pending": g.members.filter(status="pending").select_related("user") if g.is_admin(request.user) else [],
    })
