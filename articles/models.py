import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse

from core.utils import validate_image_size


def cover_path(instance, filename):
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        ext = ".jpg"
    return "articles/covers/%s%s" % (uuid.uuid4().hex, ext)


class Article(models.Model):
    DRAFT, PUBLISHED = "draft", "published"
    STATUS = [(DRAFT, "Draft"), (PUBLISHED, "Published")]

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="articles")
    title = models.CharField(max_length=160, blank=True)
    subtitle = models.CharField(max_length=240, blank=True)
    slug = models.SlugField(max_length=190, unique=True, blank=True)
    cover = models.ImageField(upload_to=cover_path, blank=True, validators=[validate_image_size])
    body = models.TextField(blank=True)                      # sanitized article HTML
    tags = models.CharField(max_length=120, blank=True)      # comma separated, lower case, max 5
    status = models.CharField(max_length=10, choices=STATUS, default=DRAFT, db_index=True)
    reading_minutes = models.PositiveSmallIntegerField(default=1)
    word_count = models.PositiveIntegerField(default=0)
    views = models.PositiveIntegerField(default=0)           # unique viewers (ArticleView rows)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    allow_comments = models.BooleanField(default=True)

    class Meta:
        ordering = ["-published_at", "-created"]
        indexes = [models.Index(fields=["status", "-published_at"])]

    def __str__(self):
        return self.title or "Untitled"

    @property
    def slug_locked(self):
        return self.status == self.PUBLISHED or bool(self.published_at)

    @property
    def is_published(self):
        return self.status == self.PUBLISHED

    @property
    def tag_list(self):
        return [t for t in self.tags.split(",") if t]

    def get_absolute_url(self):
        return reverse("articles:detail", args=[self.slug])

    def get_edit_url(self):
        return reverse("articles:edit", args=[self.pk])


class ArticleView(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="view_rows")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["article", "user"], name="uniq_article_view")]


class ArticleLike(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["article", "user"], name="uniq_article_like")]


class ArticleDislike(models.Model):
    """Private thumbs-down: excludes a Like from the same user; only the author sees the total."""
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="dislikes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["article", "user"], name="uniq_article_dislike")]


class ArticleComment(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.CharField(max_length=1000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created"]


class Saved(models.Model):
    """Save for later: an article or a post."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_items")
    article = models.ForeignKey(Article, null=True, blank=True, on_delete=models.CASCADE, related_name="saves")
    post = models.ForeignKey("feed.Post", null=True, blank=True, on_delete=models.CASCADE, related_name="saves")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(fields=["user", "article"], condition=models.Q(article__isnull=False), name="uniq_saved_article"),
            models.UniqueConstraint(fields=["user", "post"], condition=models.Q(post__isnull=False), name="uniq_saved_post"),
        ]


class ArticleDonation(models.Model):
    """A reader supports an article's author (minimum amount in settings.MIN_DONATION). Paid by card (Stripe) or from the wallet."""

    PENDING, PAID, FAILED = "pending", "paid", "failed"
    STATUS = [(PENDING, "Pending"), (PAID, "Paid"), (FAILED, "Failed")]

    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="donations")
    donor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="article_donations_sent")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="article_donations_received")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="usd")
    method = models.CharField(max_length=10, default="card")   # card | wallet
    status = models.CharField(max_length=10, choices=STATUS, default=PENDING, db_index=True)
    external_id = models.CharField(max_length=120, blank=True, db_index=True)
    message = models.CharField(max_length=140, blank=True)
    anonymous = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created", "-id"]

    def __str__(self):
        return f"{self.donor} -> {self.article_id} {self.amount} {self.status}"


class ArticleCommentLike(models.Model):
    """A like on a comment (Facebook-style)."""
    comment = models.ForeignKey(ArticleComment, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["comment", "user"], name="uniq_article_comment_like")]


class ArticleReply(models.Model):
    """A reply under a comment (one level, like Facebook)."""
    comment = models.ForeignKey(ArticleComment, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.CharField(max_length=1000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created"]
