"""#hashtags and @mentions: extraction, saving, notifications and safe linking inside rendered post HTML."""
import html as htmllib
import re
from datetime import timedelta

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from core.richtext import to_text

TAG_RE = re.compile(r"(?<![\w&/#])#([^\W\d_][\w]{1,39})")
MENTION_RE = re.compile(r"(?<![\w@./-])@([A-Za-z0-9][A-Za-z0-9_-]{0,79})")
MAX_TAGS = 15
MAX_MENTIONS = 10


def extract(text):
    tags, seen = [], set()
    for m in TAG_RE.finditer(text or ""):
        t = m.group(1).lower()
        if t not in seen:
            seen.add(t)
            tags.append(t)
    slugs = []
    for m in MENTION_RE.finditer(text or ""):
        s = m.group(1).lower().rstrip("-_")
        if s and s not in slugs:
            slugs.append(s)
    return tags[:MAX_TAGS], slugs[:MAX_MENTIONS]


def sync_post(post, notify_mentions=True):
    """Re-read hashtags and mentions of a post. New mentions notify the member (not the author, not blocked people)."""
    from accounts.models import User
    from moderation.services import is_blocked_between
    from notifications.services import notify

    from .models import Mention, Post, PostTag

    text = to_text(post.body)
    Post.objects.filter(pk=post.pk).update(plain=text.lower()[:6000])
    tags, slugs = extract(text)
    PostTag.objects.filter(post=post).exclude(tag__in=tags).delete()
    have = set(PostTag.objects.filter(post=post).values_list("tag", flat=True))
    PostTag.objects.bulk_create([PostTag(post=post, tag=t) for t in tags if t not in have])
    users = list(User.objects.filter(slug__in=slugs, is_active=True, restriction="").exclude(pk=post.author_id)) if slugs else []
    users = [u for u in users if not is_blocked_between(u, post.author)]
    from careers.models import Company

    user_slugs = {u.slug for u in User.objects.filter(slug__in=slugs)} if slugs else set()   # a member slug wins over a page slug
    companies = list(Company.objects.filter(slug__in=[x for x in slugs if x not in user_slugs])) if slugs else []
    Mention.objects.filter(post=post).exclude(user__in=users).exclude(company__in=companies).delete()
    have_u = set(Mention.objects.filter(post=post, user__isnull=False).values_list("user_id", flat=True))
    have_c = set(Mention.objects.filter(post=post, company__isnull=False).values_list("company_id", flat=True))
    for u in users:
        if u.id not in have_u:
            Mention.objects.create(post=post, user=u)
            if notify_mentions and not post.mod_state:
                notify(u, post.author, "mention", post=post)
    for c in companies:
        if c.id not in have_c:
            Mention.objects.create(post=post, company=c)
            if notify_mentions and not post.mod_state:
                for admin in User.objects.filter(pk__in=c.manager_ids()):
                    notify(admin, post.author, "page_mention", post=post, note=c.name)


def trending(days=7, limit=8):
    """Most used hashtags in public (non-group) posts over the last days."""
    from .models import PostTag

    since = timezone.now() - timedelta(days=days)
    return list(
        PostTag.objects.filter(post__created__gte=since, post__group__isnull=True, post__mod_state="")
        .values("tag").annotate(n=Count("post", distinct=True)).order_by("-n", "tag")[:limit]
    )


_SPLIT = re.compile(r"(<[^>]+>)")


def linkify(html, mentioned):
    """Turn #tags and @slugs in text nodes (outside links) into links. `mentioned` = {slug: (url, label, css class)}."""
    out, depth = [], 0
    for part in _SPLIT.split(html or ""):
        if part.startswith("<"):
            low = part.lower()
            if low.startswith("<a ") or low == "<a>":
                depth += 1
            elif low.startswith("</a"):
                depth = max(0, depth - 1)
            out.append(part)
            continue
        if depth:
            out.append(part)
            continue

        def tag(m):
            t = m.group(1)
            return '<a class="hashtag" href="%s">#%s</a>' % (reverse("feed:tag", args=[t.lower()]), t)

        def men(m):
            slug = m.group(1).lower().rstrip("-_")
            hit = mentioned.get(slug)
            if not hit:
                return m.group(0)
            url, label, cls = hit
            tail = m.group(1)[len(slug):]
            return '<a class="%s" href="%s">@%s</a>%s' % (cls, url, htmllib.escape(label), tail)

        part = TAG_RE.sub(tag, part)
        part = MENTION_RE.sub(men, part)
        out.append(part)
    return "".join(out)
