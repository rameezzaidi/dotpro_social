from django.conf import settings
from django.db import models
from django.urls import reverse

from core.utils import validate_image_size


class Post(models.Model):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posts")
    body = models.TextField(max_length=3000, blank=True)
    image = models.ImageField(upload_to="posts/%Y/%m/", blank=True, validators=[validate_image_size])
    company = models.ForeignKey("careers.Company", null=True, blank=True, on_delete=models.CASCADE, related_name="posts")
    group = models.ForeignKey("community.Group", null=True, blank=True, on_delete=models.CASCADE, related_name="posts")
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    # Repost: original post ka reference (original delete ho jaye to repost "unavailable" dikhata hai)
    is_repost = models.BooleanField(default=False)
    shared_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="reposts")
    # Moderation: "" = normal, "review" = hidden automatically after enough reports, "removed" = removed by staff
    mod_state = models.CharField(max_length=8, blank=True, default="", db_index=True)
    # plain-text copy of the body (lower-case, no tags) used for search; kept in sync by feed.social.sync_post
    plain = models.TextField(blank=True, editable=False, default="")
    is_reel = models.BooleanField(default=False, db_index=True)   # short vertical video shown in the Reels feed
    # Audience: who may see this post. "public" = anyone, "connections" = my connections only,
    # "regions" = people whose profile country is in `regions` (stored as ",PK,AE," so it can be matched in SQL)
    AUDIENCES = [("public", "Anyone"), ("connections", "Connections only"), ("regions", "Selected countries")]
    audience = models.CharField(max_length=12, choices=AUDIENCES, default="public", db_index=True)
    regions = models.CharField(max_length=300, blank=True, default="")
    pinned = models.BooleanField(default=False)  # shown first on the author's profile
    scheduled_at = models.DateTimeField(null=True, blank=True, db_index=True)  # future time = not published yet
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.author}: {self.body[:40]}"

    def get_absolute_url(self):
        return reverse("feed:post_detail", args=[self.pk])

    @property
    def region_codes(self):
        return [c for c in self.regions.split(",") if c]

    @property
    def audience_label(self):
        from core.tz import country_name

        if self.audience == "connections":
            return "Connections only"
        if self.audience == "regions":
            names = [country_name(c) or c for c in self.region_codes]
            return ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
        return ""

    def _media(self, kind):
        return [m for m in self.media.all() if m.kind == kind]

    @property
    def media_images(self):
        return self._media("image")

    @property
    def media_videos(self):
        return self._media("video")

    @property
    def media_docs(self):
        return self._media("document")


REACTIONS = [("like", "👍"), ("love", "❤️"), ("haha", "😂"), ("wow", "😮"), ("sad", "😢"), ("angry", "😡")]
REACTION_EMOJI = dict(REACTIONS)


class Like(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="likes")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="likes")
    kind = models.CharField(max_length=8, default="like", choices=[(k, k) for k, _ in REACTIONS])  # Facebook-style reaction
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "post"], name="uniq_like")]

    @property
    def emoji(self):
        return REACTION_EMOJI.get(self.kind, "👍")


class Dislike(models.Model):
    """A private "not for me" signal. It never notifies the author and the count is shown only to people who manage the post."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dislikes")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="dislikes")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "post"], name="uniq_dislike")]


class HiddenPost(models.Model):
    """"Not interested": the post disappears from this person's feeds."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="hidden_posts")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="hidden_by")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "post"], name="uniq_hidden_post")]


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments")
    body = models.TextField(max_length=1500)
    as_page = models.BooleanField(default=False)  # page admin ne page ki taraf se jawab diya
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created"]

    def __str__(self):
        return f"{self.author}: {self.body[:40]}"


class CommentLike(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comment_likes")
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="likes")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "comment"], name="uniq_comment_like")]


class PostView(models.Model):
    """Impression log: post kisi (author ke ilawa) viewer ko feed/detail me dikhai gayi.
    Impressions = rows ki tadad, Reach = alag alag viewers. Ek viewer/post par 30 min me ek hi impression."""

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="views")
    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["post", "viewer", "created"])]


class PostTag(models.Model):
    """#hashtag used in a post (stored lower-case)."""

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="tags")
    tag = models.CharField(max_length=40, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["post", "tag"], name="uniq_post_tag")]


class Mention(models.Model):
    """@member mentioned in a post."""

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="mentions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="mentioned_in")
    company = models.ForeignKey("careers.Company", null=True, blank=True, on_delete=models.CASCADE, related_name="mentioned_in")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["post", "user"], name="uniq_post_mention"),
            models.UniqueConstraint(fields=["post", "company"], name="uniq_post_company_mention"),
        ]


def media_path(instance, filename):
    import os
    import uuid

    ext = os.path.splitext(filename)[1].lower()[:8]
    return "post_media/%s/%s%s" % (instance.kind, uuid.uuid4().hex, ext)


class PostMedia(models.Model):
    """Photo, video or document (PDF, PowerPoint, Word, Excel, text) attached to a post."""

    KINDS = [("image", "Image"), ("video", "Video"), ("document", "Document")]
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="media")
    kind = models.CharField(max_length=10, choices=KINDS)
    file = models.FileField(upload_to=media_path)
    name = models.CharField(max_length=140)   # original file name, for display and download
    size = models.PositiveIntegerField(default=0)
    ext = models.CharField(max_length=8, blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    poster = models.ImageField(upload_to="post_media/poster/", blank=True)
    duration = models.FloatField(default=0)
    status = models.CharField(max_length=10, default="ready")        # ready / processing / failed
    view_count = models.PositiveIntegerField(default=0)              # unique viewers (see MediaView)

    class Meta:
        ordering = ["order", "id"]

    @property
    def playable(self):
        from .media import WEB_VIDEO

        return self.kind == "video" and self.ext in WEB_VIDEO and self.status != "failed"

    @property
    def duration_label(self):
        d = int(self.duration or 0)
        return "%d:%02d" % (d // 60, d % 60) if d else ""

    @property
    def size_label(self):
        n = self.size
        return "%.1f MB" % (n / 1048576) if n >= 1048576 else "%d KB" % max(1, round(n / 1024))

    @property
    def icon(self):
        return {"pdf": "PDF", "ppt": "PPT", "pptx": "PPT", "doc": "DOC", "docx": "DOC", "xls": "XLS", "xlsx": "XLS", "txt": "TXT", "csv": "CSV"}.get(self.ext, "FILE")


class MediaView(models.Model):
    """One row per member who watched a video/reel: this is what makes views *unique*."""

    media = models.ForeignKey(PostMedia, on_delete=models.CASCADE, related_name="views")
    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["media", "viewer"], name="uniq_media_viewer")]


class Poll(models.Model):
    """Poll attached to a post (the post text is the question)."""

    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name="poll")
    ends_at = models.DateTimeField()

    @property
    def is_open(self):
        from django.utils import timezone

        return self.ends_at > timezone.now()


class PollOption(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=80)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]


class PollVote(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="votes")
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["poll", "user"], name="uniq_poll_vote")]


def validate_story_video(f):
    from django.conf import settings
    from django.core.exceptions import ValidationError

    if not f.name.lower().endswith((".mp4", ".webm", ".mov")):
        raise ValidationError("Use an MP4, WebM or MOV clip.")
    if f.size > settings.MAX_STORY_VIDEO_MB * 1024 * 1024:
        raise ValidationError(f"Story video must be under {settings.MAX_STORY_VIDEO_MB} MB (about 15 seconds).")


class Story(models.Model):
    """A photo that disappears after 24 hours."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="stories")
    image = models.ImageField(upload_to="stories/%Y/%m/", validators=[validate_image_size], blank=True)
    video = models.FileField(upload_to="stories/%Y/%m/", blank=True, validators=[validate_story_video])
    caption = models.CharField(max_length=160, blank=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created", "id"]

    @property
    def is_video(self):
        return bool(self.video)

    @property
    def expires_at(self):
        from datetime import timedelta

        return self.created + timedelta(hours=24)


class StoryView(models.Model):
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="views")
    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["story", "viewer"], name="uniq_story_view")]


class HashtagFollow(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="followed_tags")
    tag = models.CharField(max_length=40, db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "tag"], name="uniq_tag_follow")]
