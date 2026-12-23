from collections import defaultdict
from core.richtext import to_text
from datetime import timedelta

from django.db.models import Count, Prefetch, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import REACTION_EMOJI, Comment, CommentLike, Dislike, HiddenPost, Like, Post, PostView

IMPRESSION_WINDOW = timedelta(minutes=30)


def feed_queryset(user=None):
    comments = Comment.objects.select_related("author")
    if user is not None:  # comments of people I blocked (or who blocked me) and of suspended accounts stay hidden
        from moderation.models import UserBlock

        comments = (
            comments.exclude(author_id__in=UserBlock.objects.filter(blocker=user).values("blocked_id"))
            .exclude(author_id__in=UserBlock.objects.filter(blocked=user).values("blocker_id"))
            .exclude(author__restriction__in=("suspend", "ban"))
        )
    return (
        Post.objects.select_related("author", "company", "shared_from__author", "shared_from__company")
        .annotate(like_total=Count("likes", distinct=True), comment_total=Count("comments", distinct=True))
        .filter(Q(scheduled_at__isnull=True) | Q(scheduled_at__lte=timezone.now()))
        .order_by("-created", "-id")
        .prefetch_related(Prefetch("comments", queryset=comments), "mentions__user", "mentions__company", "media", "poll__options")
    )


def visible_to(qs, user):
    """Group posts sirf us group ke active members ko (feeds, profile). Baaqi sab ko normal posts.
    Blocked people, suspended/banned authors and posts hidden by moderation never show up."""
    from moderation.services import posts_for

    qs = posts_for(qs, user)
    qs = qs.filter(Q(group__isnull=True) | Q(group__members__user=user, group__members__status="active"))
    return audience_filter(qs, user)


def audience_filter(qs, user):
    """Honour the audience chosen by the author: public / connections only / selected countries."""
    from network.services import connected_ids

    cond = Q(audience="public") | Q(author=user) | Q(audience="connections", author_id__in=connected_ids(user))
    country = (getattr(user, "country", "") or "").upper()
    if country:
        cond |= Q(audience="regions", regions__contains=f",{country},")
    return qs.filter(cond)


def can_see_audience(user, post):
    if post.audience == "public" or post.author_id == user.id or user.is_staff:
        return True
    if post.audience == "connections":
        from network.services import connected_ids

        return post.author_id in connected_ids(user)
    return bool(user.country) and user.country.upper() in post.region_codes


def can_view_post(user, post):
    from moderation.services import is_blocked_between

    if post.author_id != user.id and not user.is_staff:
        if post.mod_state or post.author.restriction in ("suspend", "ban") or is_blocked_between(user, post.author):
            return False
    if not can_see_audience(user, post):
        return False
    if not post.group_id:
        return True
    g = post.group
    return g.privacy == "public" or g.is_member(user)


def mark_liked(posts, user):
    posts = list(posts)
    if posts:
        liked = dict(Like.objects.filter(user=user, post__in=posts).values_list("post_id", "kind"))
        for p in posts:
            p.liked = p.id in liked
            p.my_kind = liked.get(p.id, "")
            p.my_emoji = REACTION_EMOJI.get(p.my_kind, "")
        disliked = set(Dislike.objects.filter(user=user, post__in=posts).values_list("post_id", flat=True))
        for p in posts:
            p.disliked = p.id in disliked
    return posts


def attach_extras(posts, user):
    """Posts par: liked, recent_likers (3), share_total, aur apni posts par impressions/reach lagata hai."""
    from chat.models import Message

    posts = mark_liked(posts, user)
    if not posts:
        return posts
    ids = [p.id for p in posts]

    likers = defaultdict(list)
    kinds = defaultdict(lambda: defaultdict(int))
    for like in Like.objects.filter(post_id__in=ids).select_related("user").order_by("-created", "-id"):
        if len(likers[like.post_id]) < 3:
            likers[like.post_id].append(like.user)
        kinds[like.post_id][like.kind] += 1
    for p in posts:  # sab se zyada use hone wali 3 reactions ke emoji
        top = sorted(kinds[p.id].items(), key=lambda kv: -kv[1])[:3]
        p.top_reactions = [REACTION_EMOJI.get(k, "👍") for k, _ in top]

    reposts = dict(Post.objects.filter(shared_from_id__in=ids).order_by().values_list("shared_from_id").annotate(c=Count("id")))
    sent = dict(Message.objects.filter(shared_post_id__in=ids).order_by().values_list("shared_post_id").annotate(c=Count("id")))

    from careers.models import Company
    from community.models import GroupMember

    managed = set(Company.objects.filter(Q(owner=user) | Q(admins=user)).values_list("id", flat=True))
    gadmin = set(GroupMember.objects.filter(user=user, role="admin", status="active").values_list("group_id", flat=True))
    for p in posts:  # page admin ya group admin: post manage + insights
        p.page_manager = bool(p.company_id and p.company_id in managed)
        p.can_manage = p.author_id == user.id or p.page_manager
        p.can_delete = p.can_manage or bool(p.group_id and p.group_id in gadmin)
        p.mod = p.page_manager or bool(p.group_id and p.group_id in gadmin)
    own = [p.id for p in posts if p.can_manage]
    dis = dict(Dislike.objects.filter(post_id__in=own).order_by().values_list("post_id").annotate(c=Count("id"))) if own else {}
    for p in posts:
        p.dislike_total = dis.get(p.id, 0) if p.can_manage else 0
    insight = {}
    if own:
        for row in PostView.objects.filter(post_id__in=own).values("post_id").annotate(imp=Count("id"), reach=Count("viewer", distinct=True)).order_by():
            insight[row["post_id"]] = (row["imp"], row["reach"])

    from growth.services import active_boost_ids

    boosted = active_boost_ids()
    for p in posts:
        p.boosted = p.id in boosted
        p.can_boost = p.author_id == user.id and not p.group_id
        p.recent_likers = likers.get(p.id, [])
        p.share_total = reposts.get(p.id, 0) + sent.get(p.id, 0)
        if p.can_manage:
            p.impressions, p.reach = insight.get(p.id, (0, 0))
    return posts


def record_impressions(posts, viewer):
    """Feed/detail me dikhai gayi posts (aur un me embed original posts) ka impression log.
    Apni post ya 30 min ke andar dubara dekhne par nahi ginta."""
    wanted = {}
    for p in posts:
        wanted[p.id] = p.author_id
        if p.is_repost and p.shared_from_id and p.shared_from:
            wanted[p.shared_from_id] = p.shared_from.author_id
    ids = [pid for pid, author in wanted.items() if author != viewer.id]
    if ids:  # page ke admins ki apne page ki posts par impressions nahi ginte
        from careers.models import Company

        managed = set(Company.objects.filter(Q(owner=viewer) | Q(admins=viewer)).values_list("id", flat=True))
        if managed:
            skip = set(Post.objects.filter(id__in=ids, company_id__in=managed).values_list("id", flat=True))
            ids = [i for i in ids if i not in skip]
    if not ids:
        return
    recent = set(
        PostView.objects.filter(viewer=viewer, post_id__in=ids, created__gte=timezone.now() - IMPRESSION_WINDOW)
        .values_list("post_id", flat=True)
    )
    PostView.objects.bulk_create([PostView(post_id=i, viewer=viewer) for i in ids if i not in recent])


def daily_series(qs, days=14, field="created"):
    """Pichhle `days` din ki roz ki ginti (user ke timezone me) — zero se bhari hui list of dict."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = qs.filter(**{f"{field}__date__gte": start}).annotate(d=TruncDate(field)).values("d").annotate(c=Count("id")).order_by("d")
    counts = {r["d"]: r["c"] for r in rows}
    series = [{"date": start + timedelta(days=i)} for i in range(days)]
    top = max([counts.get(s["date"], 0) for s in series] + [1])
    for s in series:
        s["value"] = counts.get(s["date"], 0)
        s["pct"] = round(s["value"] * 100 / top)
    return series


def share_count(post_qs_or_ids):
    """Ek ya zyada original posts ke total shares (repost + message)."""
    from chat.models import Message

    return Post.objects.filter(shared_from__in=post_qs_or_ids).count() + Message.objects.filter(shared_post__in=post_qs_or_ids).count()


# ---------------- Skill-relevant "For you" feed ----------------
import math
import re


def _skill_patterns(user):
    from careers.services import user_skill_names

    out = []
    for name in user_skill_names(user):
        if len(name) >= 2:
            out.append((name, re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.I)))
    return out


def for_you(user, limit=300):
    """Skills, connections, followed companies, engagement aur recency se ranked posts.
    Har post par matched_skills aur relevance laga deta hai. Sirf wohi posts jin ka koi taluq ho (skill match / network / followed page)."""
    from network.services import connected_ids

    now = timezone.now()
    patterns = _skill_patterns(user)
    network = connected_ids(user)
    followed = set(user.followed_companies.values_list("id", flat=True))
    since = now - timedelta(days=45)
    from growth.services import active_boost_ids

    boosted = active_boost_ids()
    base = visible_to(feed_queryset(), user).filter(created__gte=since, is_reel=False)
    qs = list(base[:limit])
    if boosted:  # boosted posts always get a chance, even if they are not among the newest
        have = {p.id for p in qs}
        qs += [p for p in base.filter(id__in=boosted) if p.id not in have]
    from .models import HashtagFollow, PostTag

    followed_tags = set(HashtagFollow.objects.filter(user=user).values_list("tag", flat=True))
    tagged = set()
    if followed_tags:  # posts with a hashtag you follow always get a chance too
        have = {p.id for p in qs}
        qs += [p for p in base.filter(tags__tag__in=followed_tags).distinct()[:60] if p.id not in have]
        tagged = set(PostTag.objects.filter(tag__in=followed_tags, post__in=[p.id for p in qs]).values_list("post_id", flat=True))
    hid = hidden_post_ids(user)
    penalty = disliked_author_weight(user)
    qs = [p for p in qs if p.id not in hid]
    ranked = []
    for p in qs:
        text = to_text(p.body)
        if p.is_repost and p.shared_from:
            text += " " + to_text(p.shared_from.body)
        matched = [n for n, rx in patterns if rx.search(text)]
        score = 3.0 * len(matched)
        if p.author_id == user.id:  # your own recent posts show up in your feed (like LinkedIn), older ones do not
            if (now - p.created) > timedelta(hours=72):
                continue
            score += 4
        if p.author_id in network and not p.company_id:
            score += 2
        if p.company_id and p.company_id in followed:
            score += 3
        if p.id in boosted:  # free boost: reaches beyond the author's network and skill matches
            score += 6.0
        if p.id in tagged:  # a hashtag you follow
            score += 4.0
        if not score:
            continue
        score += min(2.0, 0.25 * p.like_total + 0.35 * p.comment_total)
        hours = max(0.0, (now - p.created).total_seconds() / 3600)
        score += 3.0 * math.exp(-hours / 48)
        score -= 2.5 * min(penalty.get(p.author_id, 0), 3)  # authors you disliked / hid show up less
        p.matched_skills = matched
        ranked.append((score, p))
    ranked.sort(key=lambda t: (-t[0], -t[1].id))
    return [p for _s, p in ranked]


def hidden_post_ids(user):
    """Posts this person said "not interested" in or disliked: never shown in their feeds again."""
    return set(HiddenPost.objects.filter(user=user).values_list("post_id", flat=True)) | set(
        Dislike.objects.filter(user=user).values_list("post_id", flat=True)
    )


def disliked_author_weight(user):
    """author_id -> how many of their posts this person disliked/hid (used to rank those authors lower)."""
    from collections import Counter

    c = Counter(Dislike.objects.filter(user=user).values_list("post__author_id", flat=True))
    c.update(HiddenPost.objects.filter(user=user).values_list("post__author_id", flat=True))
    return c


def comment_threads(post, user):
    """Top-level comments with their replies, plus like counts and "liked by me"."""
    comments = list(post.comments.all())
    ids = [c.id for c in comments]
    counts = dict(CommentLike.objects.filter(comment_id__in=ids).order_by().values_list("comment_id").annotate(n=Count("id")))
    mine = set(CommentLike.objects.filter(comment_id__in=ids, user=user).values_list("comment_id", flat=True))
    for c in comments:
        c.like_n, c.liked_by_me, c.reply_list = counts.get(c.id, 0), c.id in mine, []
    by_id = {c.id: c for c in comments}
    top = []
    for c in comments:
        if c.parent_id and c.parent_id in by_id:
            by_id[c.parent_id].reply_list.append(c)
        elif not c.parent_id:
            top.append(c)
    return top
