from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _


# ---------------- Pages: analytics logs + inbox ----------------
class PageVisit(models.Model):
    company = models.ForeignKey("careers.Company", on_delete=models.CASCADE, related_name="visits")
    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["company", "viewer", "created"])]


class FollowEvent(models.Model):
    """Follow/unfollow ka log (follower growth chart ke liye)."""

    company = models.ForeignKey("careers.Company", on_delete=models.CASCADE, related_name="follow_events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    followed = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)


class PageThread(models.Model):
    """Ek user aur ek page ke beech conversation. Page ke admins sab mil kar jawab dete hain."""

    company = models.ForeignKey("careers.Company", on_delete=models.CASCADE, related_name="threads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="page_threads")
    updated = models.DateTimeField(auto_now_add=True, db_index=True)
    admin_unread = models.BooleanField(default=False)
    user_unread = models.BooleanField(default=False)

    class Meta:
        ordering = ["-updated"]
        constraints = [models.UniqueConstraint(fields=["company", "user"], name="uniq_page_thread")]


class PageMessage(models.Model):
    thread = models.ForeignKey(PageThread, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    from_page = models.BooleanField(default=False)
    body = models.TextField(max_length=2000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created", "id"]


# ---------------- Groups ----------------
class Group(models.Model):
    PRIVACY = [("public", _("Public: anyone can see posts and join")), ("private", _("Private: members only, join by approval"))]
    name = models.CharField(_("Group name"), max_length=100)
    slug = models.SlugField(max_length=110, unique=True, blank=True)
    description = models.TextField(_("About this group"), max_length=2000, blank=True)
    privacy = models.CharField(_("Privacy"), max_length=8, choices=PRIVACY, default="public")
    rules = models.TextField(_("Group rules (optional)"), max_length=1000, blank=True)
    cover = models.ImageField(upload_to="groups/", blank=True)
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="groups_created")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:90] or "group"
            slug, n = base, 2
            while Group.objects.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("community:group", args=[self.slug])

    @property
    def initials(self):
        return "".join(w[0] for w in self.name.split()[:2]).upper() or "G"

    def membership(self, user):
        return self.members.filter(user=user).first()

    def is_member(self, user):
        return self.members.filter(user=user, status="active").exists()

    def is_admin(self, user):
        return self.members.filter(user=user, status="active", role="admin").exists()


class GroupMember(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="group_memberships")
    role = models.CharField(max_length=6, choices=[("admin", "Admin"), ("member", "Member")], default="member")
    status = models.CharField(max_length=7, choices=[("active", "Active"), ("pending", "Pending")], default="active")
    joined = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined"]
        constraints = [models.UniqueConstraint(fields=["group", "user"], name="uniq_group_member")]
