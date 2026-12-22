"""Articles: reading time, headings + table of contents, tags, slugs, unique views, publish and share."""
import html as htmllib
import re
import uuid

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.utils.text import slugify

from core import richtext

from .models import Article, ArticleView, Saved

MAX_TAGS = 5
RESERVED = {"write", "mine", "saved", "upload-image"}
WPM = 210                                   # average reading speed
IMG_EXT = {"jpg", "jpeg", "png", "gif", "webp"}
MAX_INLINE_MB = 5


class ArticleError(Exception):
    pass


def sanitize_body(html):
    return richtext.sanitize(html, article=True)


def render_body(article):
    """Safe article HTML with ids on headings (for the table of contents), plus the contents list."""
    html = sanitize_body(article.body)
    toc, used = [], set()

    def add_id(m):
        tag, inner = m.group(1), m.group(2)
        text = htmllib.unescape(re.sub(r"<[^>]+>", "", inner)).strip()
        base = slugify(text, allow_unicode=True)[:50] or "section"
        sid, n = base, 2
        while sid in used:
            sid, n = "%s-%d" % (base, n), n + 1
        used.add(sid)
        toc.append({"id": sid, "text": text, "level": int(tag[1])})
        return '<%s id="%s">%s</%s>' % (tag, sid, inner, tag)

    html = re.sub(r"<(h[23])>(.*?)</\1>", add_id, html, flags=re.S)
    return mark_safe(html), toc


def stats(html):
    text = richtext.to_text(html)
    words = len(re.findall(r"\w+", text, flags=re.UNICODE))
    return words, max(1, round(words / WPM))


def clean_tags(raw):
    out = []
    for t in re.split(r"[,\s#]+", (raw or "").lower()):
        t = re.sub(r"[^\w-]", "", t, flags=re.UNICODE).strip("-_")[:30]
        if t and t not in out:
            out.append(t)
    return ",".join(out[:MAX_TAGS])


def unique_slug(title, exclude_pk=None):
    base = slugify(title, allow_unicode=True)[:60] or "article"
    if base in RESERVED:
        base += "-article"
    slug = base
    while Article.objects.filter(slug=slug).exclude(pk=exclude_pk).exists():
        slug = "%s-%s" % (base, uuid.uuid4().hex[:5])
    return slug


def save_article(article, *, title, subtitle, body, tags, cover=None, remove_cover=False, allow_comments=True, publish=False):
    """Save a draft or publish. Returns the article. Raises ArticleError when publishing is not possible yet."""
    body = sanitize_body(body)
    words, minutes = stats(body)
    title = (title or "").strip()[:160]
    if publish:
        if len(title) < 5:
            raise ArticleError("Give your article a title (at least 5 characters).")
        if words < 80:
            raise ArticleError("Write a little more before publishing (at least 80 words).")
    article.title = title
    article.subtitle = (subtitle or "").strip()[:240]
    article.body = body
    article.tags = clean_tags(tags)
    article.word_count, article.reading_minutes = words, minutes
    article.allow_comments = bool(allow_comments)
    if remove_cover and article.cover:
        article.cover.delete(save=False)
    if cover:
        article.cover = cover
    if publish and article.status != Article.PUBLISHED:
        article.status = Article.PUBLISHED
        article.published_at = timezone.now()
    if not article.slug or (article.status == Article.DRAFT and title and not article.slug_locked):
        article.slug = unique_slug(title or "draft", article.pk)
    article.save()
    return article


def save_inline_image(f):
    """Validated image for the article body. Returns its URL. Raises ArticleError."""
    from feed.media import _magic_ok

    ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
    if ext not in IMG_EXT:
        raise ArticleError("Use a JPG, PNG, GIF or WebP image.")
    if f.size > MAX_INLINE_MB * 1024 * 1024:
        raise ArticleError("Image must be smaller than %d MB." % MAX_INLINE_MB)
    if not _magic_ok(f, ext):
        raise ArticleError("This file is not a valid image.")
    name = default_storage.save("articles/inline/%s.%s" % (uuid.uuid4().hex, ext), f)
    return settings.MEDIA_URL + name


def record_view(article, user):
    if user.id == article.author_id or not article.is_published:
        return
    with transaction.atomic():
        _, created = ArticleView.objects.get_or_create(article=article, user=user)
        if created:
            Article.objects.filter(pk=article.pk).update(views=F("views") + 1)
            article.views += 1


def toggle_save(user, *, article=None, post=None):
    q = {"user": user, "article": article} if article else {"user": user, "post": post}
    obj = Saved.objects.filter(**q).first()
    if obj:
        obj.delete()
        return False
    Saved.objects.create(**q)
    return True


def share_to_feed(article, user, url, note=""):
    """A normal feed post that links to the article."""
    from feed.models import Post
    from feed.social import sync_post


    parts = []
    if note.strip():
        parts.append("<p>%s</p>" % htmllib.escape(note.strip()[:400]))
    parts.append("<p>📝 <strong>%s</strong></p>" % htmllib.escape(article.title))
    if article.subtitle:
        parts.append("<p>%s</p>" % htmllib.escape(article.subtitle))
    parts.append('<p><a href="%s">%s</a></p>' % (htmllib.escape(url, quote=True), htmllib.escape(url)))
    post = Post.objects.create(author=user, body=richtext.sanitize("".join(parts)))
    sync_post(post)
    return post
