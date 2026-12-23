from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from core.utils import safe_redirect
from moderation import services as mod
from network.services import connected_ids
from notifications.services import notify

from . import services
from .models import Article, ArticleComment, ArticleCommentLike, ArticleDislike, ArticleLike, ArticleReply, Saved

PAGE = 12


def _visible(user):
    """Published articles this member may see (no blocked or suspended authors)."""
    hidden = mod.blocked_pair_ids(user)
    return (Article.objects.filter(status=Article.PUBLISHED).exclude(author_id__in=hidden)
            .exclude(author__restriction__in=("suspend", "ban")).exclude(author__is_active=False).select_related("author"))


def _annotate(qs):
    return qs.annotate(like_n=Count("likes", distinct=True), comment_n=Count("comments", distinct=True))


@login_required
def article_list(request):
    scope = request.GET.get("scope", "latest")
    qs = _visible(request.user)
    q = (request.GET.get("q") or "").strip()[:80]
    tag = (request.GET.get("tag") or "").strip().lower()[:30]
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(subtitle__icontains=q) | Q(tags__icontains=q) | Q(author__first_name__icontains=q) | Q(author__last_name__icontains=q))
    if tag:
        qs = qs.filter(Q(tags=tag) | Q(tags__startswith=tag + ",") | Q(tags__endswith="," + tag) | Q(tags__contains="," + tag + ","))
    if scope == "network":
        qs = qs.filter(author_id__in=connected_ids(request.user))
    qs = _annotate(qs)
    qs = qs.order_by("-views", "-published_at") if scope == "popular" else qs.order_by("-published_at")
    page = Paginator(qs, PAGE).get_page(request.GET.get("page"))
    trending = {}
    for t in _visible(request.user).values_list("tags", flat=True)[:300]:
        for x in t.split(","):
            if x:
                trending[x] = trending.get(x, 0) + 1
    top_tags = sorted(trending, key=lambda k: -trending[k])[:10]
    return render(request, "articles/list.html", {"page": page, "scope": scope, "q": q, "tag": tag, "top_tags": top_tags})


@login_required
def article_detail(request, slug):
    article = get_object_or_404(Article.objects.select_related("author"), slug=slug)
    mine = article.author_id == request.user.id
    if not article.is_published:
        if not (mine or request.user.is_staff):
            raise Http404
    elif not mine and not request.user.is_staff:
        if mod.is_blocked_between(request.user, article.author) or article.author.restriction in ("suspend", "ban") or not article.author.is_active:
            raise Http404
    services.record_view(article, request.user)
    html, toc = services.render_body(article)
    comments = list(article.comments.select_related("author")) if article.allow_comments else []
    social_ok = _decorate_comments(comments, request.user)
    more = _visible(request.user).filter(author=article.author).exclude(pk=article.pk)[:3]
    related = []
    if article.tag_list:
        rq = Q()
        for t in article.tag_list:
            rq |= Q(tags__icontains=t)
        related = list(_visible(request.user).filter(rq).exclude(pk=article.pk).exclude(author=article.author)[:3])
    return render(request, "articles/detail.html", {
        "a": article, "body": html, "toc": toc if len(toc) >= 3 else [], "comments": comments, "more": more, "related": related,
        "liked": ArticleLike.objects.filter(article=article, user=request.user).exists(), "like_total": article.likes.count(),
        **_dislike_ctx(article, request.user, mine),
        "saved": Saved.objects.filter(article=article, user=request.user).exists(), "is_owner": mine,
        **_donation_ctx(article, request.user, mine),
        "social_ok": social_ok, "comment_total": sum(1 + len(getattr(c, "reply_list", [])) for c in comments),
        "setup_needed": (mine or request.user.is_staff) and article.is_published and not _tables_ready(article),
    })


def _form_data(request):
    p = request.POST
    return dict(title=p.get("title", ""), subtitle=p.get("subtitle", ""), body=p.get("body", ""), tags=p.get("tags", ""),
                cover=request.FILES.get("cover"), remove_cover=bool(p.get("remove_cover")), allow_comments=bool(p.get("allow_comments")))


def _check_cover(f):
    if not f:
        return None
    from feed.media import _magic_ok

    ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
    if ext not in services.IMG_EXT or not _magic_ok(f, ext):
        return _("The cover must be a JPG, PNG, GIF or WebP image.")
    if f.size > 5 * 1024 * 1024:
        return _("Image must be smaller than %(mb)s MB.") % {"mb": 5}
    return None


@login_required
def article_write(request, pk=None):
    article = get_object_or_404(Article, pk=pk, author=request.user) if pk else Article(author=request.user)
    if request.method == "POST":
        data = _form_data(request)
        if len(data["body"]) > 600000:
            return JsonResponse({"ok": False, "error": _("This text is too long.")}, status=400)
        autosave = bool(request.POST.get("autosave"))
        if autosave:                                              # background save: drafts only, never touches a live article
            if article.is_published or not (data["title"].strip() or data["body"].strip()):
                return JsonResponse({"ok": False})
            data["cover"], data["remove_cover"] = None, False
            services.save_article(article, publish=False, **data)
            return JsonResponse({"ok": True, "id": article.pk, "edit": article.get_edit_url(), "at": article.updated.strftime("%H:%M")})
        err = _check_cover(data["cover"])
        if err:
            messages.error(request, err)
            return render(request, "articles/write.html", {"a": article, "draft": data})
        publish = request.POST.get("action") == "publish" or (article.is_published and request.POST.get("action") != "draft")
        try:
            services.save_article(article, publish=publish, **data)
        except services.ArticleError as e:
            services.save_article(article, publish=False, **data)   # keep the text, just not published yet
            messages.error(request, str(e))
            return redirect(article.get_edit_url())
        if publish:
            if request.POST.get("share"):
                services.share_to_feed(article, request.user, request.build_absolute_uri(article.get_absolute_url()), request.POST.get("share_note", ""))
            messages.success(request, _("Article published."))
            return redirect(article.get_absolute_url())
        messages.success(request, _("Draft saved."))
        return redirect(article.get_edit_url())
    return render(request, "articles/write.html", {"a": article})


@login_required
@require_POST
def upload_image(request):
    f = request.FILES.get("image")
    if not f:
        return JsonResponse({"ok": False, "error": _("Choose an image.")}, status=400)
    try:
        url = services.save_inline_image(f)
    except services.ArticleError as e:
        return JsonResponse({"ok": False, "error": str(e)}, status=400)
    return JsonResponse({"ok": True, "url": url})


@login_required
def my_articles(request):
    tab = request.GET.get("tab", "published")
    qs = Article.objects.filter(author=request.user).annotate(like_n=Count("likes", distinct=True), comment_n=Count("comments", distinct=True))
    drafts, published = qs.filter(status=Article.DRAFT), qs.filter(status=Article.PUBLISHED)
    rows = drafts if tab == "drafts" else published
    totals = {"views": sum(a.views for a in published), "likes": sum(a.like_n for a in published), "comments": sum(a.comment_n for a in published), "count": published.count()}
    return render(request, "articles/mine.html", {"rows": rows, "tab": tab, "draft_n": drafts.count(), "totals": totals})


@login_required
@require_POST
def article_delete(request, pk):
    a = get_object_or_404(Article, pk=pk, author=request.user)
    a.delete()
    messages.success(request, _("Article deleted."))
    return redirect("articles:mine")


@login_required
@require_POST
def article_like(request, pk):
    a = get_object_or_404(_visible(request.user), pk=pk)
    obj = ArticleLike.objects.filter(article=a, user=request.user).first()
    if obj:
        obj.delete()
        liked = False
    else:
        ArticleLike.objects.create(article=a, user=request.user)
        _safe_clear_dislike(a, request.user)  # like and dislike exclude each other
        liked = True
    if request.headers.get("x-requested-with") == "XMLHttpRequest" or "json" in request.headers.get("accept", ""):
        return JsonResponse({"liked": liked, "count": a.likes.count()})
    return safe_redirect(request, a.get_absolute_url())


@login_required
@require_POST
def article_dislike(request, pk):
    a = get_object_or_404(_visible(request.user), pk=pk)
    if a.author_id == request.user.id:
        return safe_redirect(request, a.get_absolute_url())
    obj = ArticleDislike.objects.filter(article=a, user=request.user).first()
    if obj:
        obj.delete()
        disliked = False
    else:
        ArticleDislike.objects.create(article=a, user=request.user)
        ArticleLike.objects.filter(article=a, user=request.user).delete()
        disliked = True
    if request.headers.get("x-requested-with") == "XMLHttpRequest" or "json" in request.headers.get("accept", ""):
        return JsonResponse({"disliked": disliked, "liked": False, "count": a.likes.count()})
    return safe_redirect(request, a.get_absolute_url())


@login_required
@require_POST
def comment_add(request, pk):
    a = get_object_or_404(_visible(request.user), pk=pk, allow_comments=True)
    body = (request.POST.get("body") or "").strip()[:1000]
    if body:
        ArticleComment.objects.create(article=a, author=request.user, body=body)
        if a.author_id != request.user.id:
            notify(a.author, request.user, "article_comment", link=a.get_absolute_url() + "#comments", note=a.title[:60])
    return redirect(a.get_absolute_url() + "#comments")


def _decorate_comments(comments, user):
    """Attach like counts and replies to each comment. Returns False (and shows plain comments) if the tables are not migrated yet."""
    from django.db import DatabaseError, transaction

    for c in comments:
        c.reply_list, c.like_n, c.liked = [], 0, False
    if not comments:
        return True
    try:
        with transaction.atomic():
            by_id = {c.pk: c for c in comments}
            for r in ArticleReply.objects.filter(comment_id__in=by_id).select_related("author"):
                by_id[r.comment_id].reply_list.append(r)
            for cid, uid in ArticleCommentLike.objects.filter(comment_id__in=by_id).values_list("comment_id", "user_id"):
                by_id[cid].like_n += 1
                by_id[cid].liked = by_id[cid].liked or uid == user.id
        return True
    except DatabaseError:
        return False


def _tables_ready(article):
    """True when the donation and dislike tables exist (used to show a setup hint to the author/admin)."""
    from django.db import DatabaseError, transaction

    from .models import ArticleDonation

    try:
        with transaction.atomic():
            ArticleDonation.objects.filter(article=article).exists()
            ArticleDislike.objects.filter(article=article).exists()
            ArticleReply.objects.filter(comment__article=article).exists()
        return True
    except DatabaseError:
        return False


@login_required
@require_POST
def comment_like(request, pk):
    from django.db import DatabaseError

    c = get_object_or_404(ArticleComment.objects.select_related("article", "author"), pk=pk)
    a = get_object_or_404(_visible(request.user), pk=c.article_id)
    try:
        obj = ArticleCommentLike.objects.filter(comment=c, user=request.user).first()
        if obj:
            obj.delete()
        else:
            ArticleCommentLike.objects.create(comment=c, user=request.user)
    except DatabaseError:
        messages.error(request, _("Comment likes are not ready yet. Please try again later."))
    return redirect(f"{a.get_absolute_url()}#c{c.pk}")


@login_required
@require_POST
def reply_add(request, pk):
    from django.db import DatabaseError

    c = get_object_or_404(ArticleComment.objects.select_related("article", "author"), pk=pk)
    a = get_object_or_404(_visible(request.user), pk=c.article_id, allow_comments=True)
    body = (request.POST.get("body") or "").strip()[:1000]
    if body:
        try:
            ArticleReply.objects.create(comment=c, author=request.user, body=body)
        except DatabaseError:
            messages.error(request, _("Replies are not ready yet. Please try again later."))
        else:
            link = f"{a.get_absolute_url()}#c{c.pk}"
            if c.author_id != request.user.id:
                notify(c.author, request.user, "article_comment", link=link, note=a.title[:60])
            if a.author_id not in (request.user.id, c.author_id):
                notify(a.author, request.user, "article_comment", link=link, note=a.title[:60])
    return redirect(f"{a.get_absolute_url()}#c{c.pk}")


@login_required
@require_POST
def reply_delete(request, pk):
    r = get_object_or_404(ArticleReply.objects.select_related("comment__article"), pk=pk)
    art = r.comment.article
    if request.user.id not in (r.author_id, art.author_id) and not request.user.is_staff:
        raise Http404
    url = f"{art.get_absolute_url()}#c{r.comment_id}"
    r.delete()
    return redirect(url)


@login_required
@require_POST
def comment_delete(request, pk):
    c = get_object_or_404(ArticleComment.objects.select_related("article"), pk=pk)
    if request.user.id not in (c.author_id, c.article.author_id) and not request.user.is_staff:
        raise Http404
    url = c.article.get_absolute_url() + "#comments"
    c.delete()
    return redirect(url)


@login_required
@require_POST
def article_save(request, pk):
    a = get_object_or_404(_visible(request.user), pk=pk)
    on = services.toggle_save(request.user, article=a)
    messages.success(request, _("Saved to your reading list.") if on else _("Removed from your reading list."))
    return safe_redirect(request, a.get_absolute_url())


@login_required
@require_POST
def post_save(request, pk):
    from feed.models import Post
    from feed.services import can_view_post

    p = get_object_or_404(Post, pk=pk)
    if not can_view_post(request.user, p):
        raise Http404
    on = services.toggle_save(request.user, post=p)
    messages.success(request, _("Saved to your reading list.") if on else _("Removed from your reading list."))
    return safe_redirect(request, p.get_absolute_url())


@login_required
@require_POST
def article_share(request, pk):
    a = get_object_or_404(_visible(request.user), pk=pk)
    services.share_to_feed(a, request.user, request.build_absolute_uri(a.get_absolute_url()), request.POST.get("note", ""))
    messages.success(request, _("Shared on your feed."))
    return redirect("feed:home")


@login_required
def saved_list(request):
    from feed.services import attach_extras, can_view_post

    tab = request.GET.get("tab", "all")
    rows = list(Saved.objects.filter(user=request.user).select_related("article__author", "post__author")[:200])
    hidden = mod.blocked_pair_ids(request.user)
    items = []
    for r in rows:
        if r.article_id:
            a = r.article
            if a.is_published and a.author_id not in hidden:
                items.append(("article", a, r))
        elif r.post_id and r.post.author_id not in hidden and not r.post.mod_state and can_view_post(request.user, r.post):
            items.append(("post", r.post, r))
    if tab == "articles":
        items = [i for i in items if i[0] == "article"]
    elif tab == "posts":
        items = [i for i in items if i[0] == "post"]
    posts = [i[1] for i in items if i[0] == "post"]
    if posts:
        attach_extras(posts, request.user)
    return render(request, "articles/saved.html", {"items": items, "tab": tab})


@login_required
@require_POST
def article_donate(request, pk):
    from django.urls import reverse

    from creator import payments as pay

    from . import donations

    article = get_object_or_404(Article.objects.select_related("author"), pk=pk)
    if not article.is_published:
        raise Http404
    method = request.POST.get("method", "card")
    amount = request.POST.get("amount_custom") or request.POST.get("amount")
    msg, anon = request.POST.get("message", ""), bool(request.POST.get("anonymous"))
    try:
        if method == "card":
            if not pay.stripe_enabled():
                raise donations.DonationError(_("Card payments are not enabled yet."))
            base = request.build_absolute_uri("/")[:-1]
            back = base + article.get_absolute_url()
            return redirect(donations.start_card(article, request.user, amount, msg, anon, back + "?donated=1", back))
        donations.pay_from_wallet(article, request.user, amount, msg, anon)
        messages.success(request, _("Thank you! Your donation was sent to the author."))
    except donations.DonationError as e:
        messages.error(request, str(e))
    return redirect(article)


def _donation_ctx(article, user, mine):
    """Donation box data. Never lets a donation problem (e.g. table not migrated yet) break the article page."""
    from django.db import DatabaseError
    from django.db.models import Sum

    from creator import payments as pay
    from creator import services as wallet

    from . import donations
    from .models import ArticleDonation

    off = {"don_enabled": False, "don_preview": False, "don_count": 0, "don_total": 0, "don_min": donations.minimum(), "don_symbol": donations.symbol(), "don_presets": donations.presets(), "don_recent": []}
    if not article.is_published:
        return off  # drafts and previews have no donation box
    try:
        paid = article.donations.filter(status=ArticleDonation.PAID)
        agg = paid.aggregate(t=Sum("amount"))
        ctx = {
            "don_min": donations.minimum(), "don_symbol": donations.symbol(), "don_presets": donations.presets(), "don_card": pay.stripe_enabled(), "don_total": agg["t"] or 0, "don_count": paid.count(),
            "don_enabled": not mine, "don_preview": mine, "don_recent": [d for d in paid.select_related("donor")[:5]],
        }
        if user.is_authenticated:
            ctx["don_balance"] = wallet.wallet_for(user).balance
            ctx["don_fee"] = wallet.fee_percent()
        return ctx
    except DatabaseError:
        return off


def _dislike_ctx(article, user, mine):
    from django.db import DatabaseError

    try:
        return {"disliked": ArticleDislike.objects.filter(article=article, user=user).exists(),
                "dislike_total": article.dislikes.count() if mine else None, "dislike_ok": True}
    except DatabaseError:  # table not migrated yet: hide the button instead of failing the page
        return {"disliked": False, "dislike_total": None, "dislike_ok": False}


def _safe_clear_dislike(article, user):
    from django.db import DatabaseError

    try:
        ArticleDislike.objects.filter(article=article, user=user).delete()
    except DatabaseError:
        pass
