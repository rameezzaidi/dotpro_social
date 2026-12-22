from django import template

from core import richtext

register = template.Library()


@register.filter
def rich(value):
    """Render stored text safely: sanitized HTML, or escaped plain text for old content."""
    return richtext.render_rich(value)


@register.filter
def plain(value):
    """Plain-text version (for truncated previews)."""
    return richtext.to_text(value)


@register.filter
def post_body(post):
    """Post text as safe HTML with #hashtags and @mentions turned into links."""
    from feed.social import linkify

    html = richtext.render_rich(post.body)
    if not html:
        return html
    mentioned = {}
    for m in post.mentions.all():
        if m.user_id:
            mentioned[m.user.slug] = (m.user.get_absolute_url(), m.user.full_name, "mention")
        elif m.company_id:
            mentioned[m.company.slug] = (m.company.get_absolute_url(), m.company.name, "mention page-mention")
    from django.utils.safestring import mark_safe

    return mark_safe(linkify(str(html), mentioned))


@register.simple_tag
def poll_state(post, user):
    """Poll of a post with per-option counts/percentages and my vote, or None."""
    from django.db.models import Count

    from feed.models import PollVote

    poll = getattr(post, "poll", None) if hasattr(post, "poll") else None
    try:
        poll = post.poll
    except Exception:
        return None
    options = list(poll.options.annotate(n=Count("votes")))
    total = sum(o.n for o in options)
    mine = PollVote.objects.filter(poll=poll, user=user).values_list("option_id", flat=True).first()
    show = bool(mine) or not poll.is_open or post.author_id == user.id
    for o in options:
        o.pct = round(100 * o.n / total) if total else 0
    return {"poll": poll, "options": options, "total": total, "mine": mine, "show": show, "open": poll.is_open}
