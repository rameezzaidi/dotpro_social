from django.contrib import messages
from django.contrib.auth.decorators import login_required
from datetime import timedelta

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from core.utils import safe_redirect
from network.services import attach_relations, connected_ids, suggestions
from notifications.services import notify

from .forms import CommentForm, PostForm
from .models import Comment, CommentLike, Dislike, HiddenPost, Like, Post, PostView
from .services import comment_threads, hidden_post_ids, attach_extras, can_view_post, daily_series, feed_queryset, for_you, visible_to, record_impressions, share_count


def story_users(user, limit=12):
    """Instagram-style row: connections who posted in the last 36 hours (people with fresh activity first)."""
    ids = connected_ids(user)
    if not ids:
        return []
    since = timezone.now() - timedelta(hours=36)
    rows = visible_to(feed_queryset(), user).filter(
        author_id__in=ids, created__gte=since, company__isnull=True, group__isnull=True
    ).order_by("-created").values_list("author_id", "is_reel")[:80]
    order, reel = [], set()
    for aid, is_reel in rows:
        if aid not in order:
            order.append(aid)
        if is_reel:
            reel.add(aid)
    users = {u.id: u for u in user.__class__.objects.filter(id__in=order[:limit])}
    out = []
    for aid in order[:limit]:
        if aid in users:
            users[aid].story_reel = aid in reel
            out.append(users[aid])
    return out


def _live_now(user):
    from live.services import visible

    return list(visible(user).filter(status="live").order_by("-started_at")[:3])


@login_required
def home(request):
    scope = request.GET.get("scope", "foryou")
    if scope not in ("foryou", "connections", "all"):
        scope = "foryou"
    if scope == "foryou":
        items = for_you(request.user)
    else:
        items = visible_to(feed_queryset(), request.user)
        if scope == "connections":
            ids = connected_ids(request.user) | {request.user.id}
            followed = list(request.user.followed_companies.values_list("id", flat=True))
            mine = list(request.user.group_memberships.filter(status="active").values_list("group_id", flat=True))
            items = items.filter(
                Q(author_id__in=ids, company__isnull=True, group__isnull=True) | Q(company_id__in=followed) | Q(group_id__in=mine)
            )
        else:  # discover: group posts yahan nahi
            items = items.filter(group__isnull=True)
        items = items.filter(is_reel=False).exclude(id__in=hidden_post_ids(request.user))
    page = Paginator(items, 10).get_page(request.GET.get("page"))
    posts = attach_extras(page.object_list, request.user)
    record_impressions(posts, request.user)
    return render(
        request,
        "feed/home.html",
        {
            "stories": story_users(request.user),
            "page": page,
            "posts": posts,
            "scope": scope,
            "no_skills": not request.user.skills.exists(),
            "live_now": _live_now(request.user),
            "my_pages": request.user.companies.all()[:3],
            "profile_views_7d": request.user.profile_views.filter(created__gte=timezone.now() - timedelta(days=7)).count(),
            "post_impressions_7d": PostView.objects.filter(post__author=request.user, created__gte=timezone.now() - timedelta(days=7)).count(),
            "post_form": PostForm(),
            "countries": __import__("core.tz", fromlist=["countries"]).countries(),
            "comment_form": CommentForm(),
            "suggested": suggestions(request.user, 4),
            "connection_count": len(connected_ids(request.user)),
            "trending": __import__("feed.social", fromlist=["trending"]).trending(),
        },
    )


def _parse_schedule(raw):
    """datetime-local text (in the user's timezone) -> aware datetime in the future, or None."""
    import datetime as dt

    if not raw:
        return None
    try:
        when = timezone.make_aware(dt.datetime.fromisoformat(raw.strip()), timezone.get_current_timezone())
    except (ValueError, TypeError):
        return None
    return when if when > timezone.now() + timedelta(minutes=1) else None


@login_required
@require_POST
def post_create(request):
    form = PostForm(request.POST, request.FILES)
    if form.is_valid():
        post = form.save(commit=False)
        post.author = request.user
        post.regions = form.region_value
        when = _parse_schedule(request.POST.get("scheduled_at"))
        if when:
            post.scheduled_at = when
        post.save()
        form.save_media(post)
        if when:
            Post.objects.filter(pk=post.pk).update(created=when)
            messages.success(request, _("Post scheduled. You can see it under Scheduled posts."))
            return redirect("feed:scheduled")
        messages.success(request, _("Post published."))
    else:
        for errs in form.errors.values():
            for e in errs:
                messages.error(request, e)
    return redirect("feed:home")


@login_required
def post_detail(request, pk):
    post = get_object_or_404(feed_queryset(request.user).select_related("group", "author"), pk=pk)
    if not can_view_post(request.user, post):
        raise Http404
    attach_extras([post], request.user)
    record_impressions([post], request.user)
    return render(request, "feed/post_detail.html", {"post": post, "comment_form": CommentForm(), "threads": comment_threads(post, request.user)})


@login_required
@require_POST
def post_delete(request, pk):
    post = get_object_or_404(Post.objects.select_related("group"), pk=pk)
    if post.author_id != request.user.id and not (post.group_id and post.group.is_admin(request.user)):
        raise Http404
    post.delete()
    messages.info(request, _("Post deleted."))
    return safe_redirect(request, "feed:home")


@login_required
@require_POST
def like_toggle(request, pk):
    post = get_object_or_404(Post.objects.select_related("group"), pk=pk)
    if not can_view_post(request.user, post):
        raise Http404
    from .models import REACTION_EMOJI

    kind = request.POST.get("kind", "like")
    if kind not in REACTION_EMOJI:
        kind = "like"
    like, created = Like.objects.get_or_create(user=request.user, post=post, defaults={"kind": kind})
    liked, mine = True, kind
    Dislike.objects.filter(user=request.user, post=post).delete()  # liking and disliking exclude each other
    if created:
        notify(post.author, request.user, "like", post=post)
    elif request.POST.get("kind") and like.kind != kind:  # reaction badal di (Facebook jesa)
        like.kind = kind
        like.save(update_fields=["kind"])
    else:  # wohi reaction dobara / simple click = hata do
        like.delete()
        liked, mine = False, ""
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"liked": liked, "kind": mine, "emoji": REACTION_EMOJI.get(mine, ""), "count": post.likes.count(), "disliked": False})
    return safe_redirect(request, "feed:home")


@login_required
@require_POST
def dislike_toggle(request, pk):
    post = get_object_or_404(Post.objects.select_related("group"), pk=pk)
    if not can_view_post(request.user, post):
        raise Http404
    d, created = Dislike.objects.get_or_create(user=request.user, post=post)
    if created:
        Like.objects.filter(user=request.user, post=post).delete()
    else:
        d.delete()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"disliked": created, "liked": False, "count": post.likes.count()})
    return safe_redirect(request, "feed:home")


@login_required
@require_POST
def comment_add(request, pk):
    post = get_object_or_404(Post.objects.select_related("group", "company"), pk=pk)
    if not can_view_post(request.user, post):
        raise Http404
    form = CommentForm(request.POST)
    if form.is_valid():
        c = form.save(commit=False)
        c.post, c.author = post, request.user
        pid = request.POST.get("parent")
        if pid and pid.isdigit():
            parent = Comment.objects.filter(pk=int(pid), post=post).first()
            if parent:
                c.parent = parent.parent or parent  # replies stay one level deep
        c.as_page = bool(post.company_id and post.company.can_manage(request.user) and request.POST.get("as_page"))
        c.save()
        notify(post.author, request.user, "comment", post=post)
        if c.parent_id and c.parent.author_id not in (post.author_id, request.user.id):
            notify(c.parent.author, request.user, "comment", post=post)
    else:
        for errs in form.errors.values():
            for e in errs:
                messages.error(request, e)
    return redirect(f"{post.get_absolute_url()}#comments")


@login_required
@require_POST
def comment_delete(request, pk):
    comment = get_object_or_404(Comment.objects.select_related("post__company", "post__group"), pk=pk)
    post = comment.post
    moderator = (post.company_id and post.company.can_manage(request.user)) or (post.group_id and post.group.is_admin(request.user))
    if not moderator and request.user.id not in (comment.author_id, post.author_id):
        messages.error(request, _("You cannot delete this comment."))
    else:
        comment.delete()
    return redirect(f"{comment.post.get_absolute_url()}#comments")


@login_required
@require_POST
def repost(request, pk):
    src = get_object_or_404(Post.objects.select_related("shared_from", "group"), pk=pk)
    if src.is_repost:
        src = src.shared_from
    if src is None:
        messages.error(request, _("This post is no longer available."))
    elif src.audience != "public":
        messages.error(request, _("This post has a limited audience and cannot be shared."))
    elif src.group_id and src.group.privacy == "private":
        messages.error(request, _("Posts from private groups cannot be shared."))
    elif src.author_id == request.user.id:
        messages.error(request, _("You cannot repost your own post."))
    elif Post.objects.filter(author=request.user, shared_from=src).exists():
        messages.info(request, _("You have already reposted this."))
    else:
        Post.objects.create(author=request.user, body=(request.POST.get("body") or "").strip()[:3000], is_repost=True, shared_from=src)
        notify(src.author, request.user, "share", post=src)
        messages.success(request, _("Reposted to your feed."))
    return safe_redirect(request, "feed:home")


@login_required
def post_likes(request, pk):
    post = get_object_or_404(Post.objects.select_related("author"), pk=pk)
    from .models import REACTIONS as _R

    by_kind = dict(Like.objects.filter(post=post).order_by().values_list("kind").annotate(n=Count("id")))
    tabs = [(k, e, by_kind[k]) for k, e in _R if by_kind.get(k)]
    active = request.GET.get("kind") if request.GET.get("kind") in by_kind else ""
    likes = Like.objects.filter(post=post).select_related("user").order_by("-created", "-id")
    if active:
        likes = likes.filter(kind=active)
    page = Paginator(likes, 30).get_page(request.GET.get("page"))
    from .models import REACTION_EMOJI

    people = attach_relations(request.user, [l.user for l in page.object_list])
    kinds = {l.user_id: l.kind for l in page.object_list}
    for u in people:
        u.react_emoji = REACTION_EMOJI.get(kinds.get(u.id), "👍")
    return render(request, "feed/likes.html", {"post": post, "page": page, "people": people, "total": page.paginator.count, "tabs": tabs, "active": active, "all_total": sum(by_kind.values())})


def _metrics(posts_qs, since=None):
    """Ek post-queryset ke impressions/reach/likes/comments/shares (since ke baad)."""
    from chat.models import Message

    views = PostView.objects.filter(post__in=posts_qs)
    likes = Like.objects.filter(post__in=posts_qs)
    comments = Comment.objects.filter(post__in=posts_qs)
    reposts = Post.objects.filter(shared_from__in=posts_qs)
    sent = Message.objects.filter(shared_post__in=posts_qs)
    if since:
        views, likes, comments = views.filter(created__gte=since), likes.filter(created__gte=since), comments.filter(created__gte=since)
        reposts, sent = reposts.filter(created__gte=since), sent.filter(created__gte=since)
    imp = views.count()
    m = {
        "impressions": imp,
        "reach": views.values("viewer").distinct().count(),
        "likes": likes.count(),
        "comments": comments.count(),
        "shares": reposts.count() + sent.count(),
    }
    m["engagement"] = m["likes"] + m["comments"] + m["shares"]
    m["rate"] = round(m["engagement"] * 100 / imp, 1) if imp else 0
    return m, views


@login_required
def analytics(request):
    mine = Post.objects.filter(author=request.user)
    since = timezone.now() - timedelta(days=28)
    metrics, views = _metrics(mine, since)
    series = daily_series(views, 14)
    recent = attach_extras(feed_queryset().filter(author=request.user)[:15], request.user)
    return render(request, "feed/analytics.html", {"m": metrics, "series": series, "posts": recent, "post_count": mine.count()})


@login_required
def post_analytics(request, pk):
    post = get_object_or_404(Post.objects.select_related("author", "shared_from__author", "company"), pk=pk)
    if post.author_id != request.user.id and not (post.company_id and post.company.can_manage(request.user)):
        raise Http404
    only = Post.objects.filter(pk=post.pk)
    metrics, views = _metrics(only)
    series = daily_series(views, 14)
    likers = Like.objects.filter(post=post).select_related("user").order_by("-created")[:10]
    return render(request, "feed/post_analytics.html", {"post": post, "m": metrics, "series": series, "likers": likers})


@login_required
def tag_detail(request, tag):
    """All visible posts that use #tag."""
    tag = tag.lower()[:40]
    items = visible_to(feed_queryset(request.user), request.user).filter(tags__tag=tag).filter(group__isnull=True).distinct()
    page = Paginator(items, 10).get_page(request.GET.get("page"))
    posts = attach_extras(page.object_list, request.user)
    record_impressions(posts, request.user)
    from .social import trending

    return render(request, "feed/tag.html", {"tag": tag, "page": page, "posts": posts, "comment_form": CommentForm(), "trending": trending(7, 10)})


@login_required
def mention_lookup(request):
    """@mention suggestions for the editor: my connections first, then other members."""
    from accounts.models import User
    from moderation.services import users_for

    q = request.GET.get("q", "").strip()[:40]
    if not q:
        return JsonResponse({"items": []})
    mine = connected_ids(request.user)
    qs = users_for(User.objects.filter(is_active=True, is_staff=False).exclude(pk=request.user.pk), request.user)
    qs = qs.filter(Q(first_name__istartswith=q) | Q(last_name__istartswith=q) | Q(slug__istartswith=q.lower().replace(" ", "-")))
    people = sorted(qs[:30], key=lambda u: (u.id not in mine, u.full_name.lower()))[:6]
    items = [{"slug": u.slug, "name": u.full_name, "headline": u.headline[:60], "connected": u.id in mine} for u in people]
    from careers.models import Company

    pages = Company.objects.filter(Q(name__istartswith=q) | Q(slug__istartswith=q.lower().replace(" ", "-")))[:4]
    items += [{"slug": c.slug, "name": c.name, "headline": _("Company page"), "connected": False, "page": True} for c in pages]
    return JsonResponse({"items": items[:8]})


@login_required
@require_POST
def poll_vote(request, pk):
    from .models import Poll, PollOption, PollVote

    post = get_object_or_404(Post.objects.select_related("group", "author"), pk=pk)
    if not can_view_post(request.user, post):
        raise Http404
    poll = get_object_or_404(Poll, post=post)
    opt = PollOption.objects.filter(poll=poll, pk=request.POST.get("option") or 0).first()
    if not poll.is_open:
        messages.info(request, _("This poll has ended."))
    elif not opt:
        messages.error(request, _("Choose one of the options."))
    else:
        _vote, created = PollVote.objects.get_or_create(poll=poll, user=request.user, defaults={"option": opt})
        if not created:
            messages.info(request, _("You have already voted in this poll."))
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    return safe_redirect(request, "feed:home")


@login_required
@require_POST
def media_view(request, pk):
    """Count a unique view of a video/reel (once per member, never the author)."""
    from django.db.models import F

    from .models import MediaView, PostMedia

    m = get_object_or_404(PostMedia.objects.select_related("post__group", "post__author"), pk=pk, kind="video")
    if not can_view_post(request.user, m.post):
        raise Http404
    if m.post.author_id != request.user.id:
        _v, created = MediaView.objects.get_or_create(media=m, viewer=request.user)
        if created:
            PostMedia.objects.filter(pk=m.pk).update(view_count=F("view_count") + 1)
    m.refresh_from_db(fields=["view_count"])
    return JsonResponse({"views": m.view_count})


# ------------------------------------------------------------------ Reels
def _reel_qs(user):
    return visible_to(feed_queryset(user), user).filter(is_reel=True, group__isnull=True)


@login_required
def reels(request):
    """Full-screen vertical feed of short videos."""
    items = list(_reel_qs(request.user)[:30])
    start = request.GET.get("start")
    if start and start.isdigit():
        first = next((p for p in items if p.pk == int(start)), None) or _reel_qs(request.user).filter(pk=int(start)).first()
        if first:
            items = [first] + [p for p in items if p.pk != first.pk]
    items = attach_extras(items, request.user)
    record_impressions(items, request.user)
    return render(request, "feed/reels.html", {"reels": items})


@login_required
def reel_create(request):
    from . import media, video
    from core.richtext import sanitize
    from .models import PostMedia

    if request.method == "POST":
        f = request.FILES.get("video")
        caption = sanitize(request.POST.get("caption", "")[:1500])
        errors = []
        if not f:
            errors.append(_("Choose a video for your reel."))
        else:
            items, errs = media.validate_files([f])
            errors += errs
            if items and items[0][1] != "video":
                errors.append(_("A reel must be a video."))
            elif items and f.size > settings.MAX_REEL_MB * 1024 * 1024:
                errors.append(_("Reels can be up to %(mb)s MB.") % {"mb": settings.MAX_REEL_MB})
        if not errors:
            post = Post.objects.create(author=request.user, body=caption, is_reel=True)
            m = media.save_media(post, items)[0]
            dur = 0
            if video.FFPROBE:
                dur, _w, _h = video.probe(m.file.path)
            if dur and dur > settings.MAX_REEL_SECONDS + 1:
                post.delete()
                errors.append(_("Reels can be up to %(s)s seconds long.") % {"s": settings.MAX_REEL_SECONDS})
            else:
                messages.success(request, _("Your reel is live."))
                return redirect("%s?start=%s" % (reverse("feed:reels"), post.pk))
        for e in errors:
            messages.error(request, e)
    return render(request, "feed/reel_new.html", {"max_mb": settings.MAX_REEL_MB, "max_s": settings.MAX_REEL_SECONDS})


# ---------- Phase 26: post menu, scheduling, pinning, hide, comment likes ----------
def _own_post(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if post.author_id != request.user.id:
        raise Http404
    return post


@login_required
def post_edit(request, pk):
    from .forms import PostEditForm

    post = _own_post(request, pk)
    if post.is_repost and not post.body and not post.shared_from_id:
        raise Http404
    form = PostEditForm(request.POST or None, instance=post)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.edited_at = timezone.now()
        obj.save()
        messages.success(request, _("Post updated."))
        return redirect(obj.get_absolute_url() if not obj.scheduled_at or obj.scheduled_at <= timezone.now() else "feed:scheduled")
    return render(request, "feed/post_edit.html", {"post": post, "form": form})


@login_required
@require_POST
def post_pin(request, pk):
    post = _own_post(request, pk)
    if post.company_id or post.group_id or (post.scheduled_at and post.scheduled_at > timezone.now()):
        messages.error(request, _("This post cannot be pinned."))
        return safe_redirect(request, "feed:home")
    if post.pinned:
        post.pinned = False
        post.save(update_fields=["pinned"])
        messages.info(request, _("Post unpinned."))
    else:
        Post.objects.filter(author=request.user, pinned=True).update(pinned=False)
        post.pinned = True
        post.save(update_fields=["pinned"])
        messages.success(request, _("Pinned to the top of your profile."))
    return safe_redirect(request, "feed:home")


@login_required
@require_POST
def post_hide(request, pk):
    post = get_object_or_404(Post.objects.select_related("group"), pk=pk)
    if not can_view_post(request.user, post):
        raise Http404
    h, created = HiddenPost.objects.get_or_create(user=request.user, post=post)
    if not created:
        h.delete()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"hidden": created})
    return safe_redirect(request, "feed:home")


@login_required
def scheduled(request):
    posts = Post.objects.filter(author=request.user, scheduled_at__gt=timezone.now()).order_by("scheduled_at")
    return render(request, "feed/scheduled.html", {"posts": posts})


@login_required
@require_POST
def post_publish_now(request, pk):
    post = _own_post(request, pk)
    if post.scheduled_at and post.scheduled_at > timezone.now():
        now = timezone.now()
        Post.objects.filter(pk=post.pk).update(scheduled_at=None, created=now)
        messages.success(request, _("Post published."))
        return redirect(post.get_absolute_url())
    return redirect("feed:scheduled")


@login_required
@require_POST
def comment_like(request, pk):
    c = get_object_or_404(Comment.objects.select_related("post__group"), pk=pk)
    if not can_view_post(request.user, c.post):
        raise Http404
    like, created = CommentLike.objects.get_or_create(user=request.user, comment=c)
    if not created:
        like.delete()
    return redirect(f"{c.post.get_absolute_url()}#c{c.pk}")
