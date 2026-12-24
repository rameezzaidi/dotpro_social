from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.utils.text import slugify

from core.utils import validate_image_size

AVATAR_COLORS = ["#2f55d4", "#0e7490", "#5b5fc7", "#0f766e", "#475569", "#9a3412", "#7c3a6b", "#1d4ed8"]


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, email, password, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self._create(email, password, **extra)


class User(AbstractUser):
    username = None
    email = models.EmailField(unique=True)
    slug = models.SlugField(max_length=80, unique=True, blank=True)
    headline = models.CharField(max_length=160, blank=True)
    location = models.CharField(max_length=120, blank=True)
    about = models.TextField(max_length=2600, blank=True)
    website = models.URLField(blank=True)
    open_to_work = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False, db_index=True)
    language = models.CharField(max_length=5, default="en")
    # Privacy & messaging
    MSG_CHOICES = [("everyone", "Everyone (non-connections go to message requests)"), ("connections", "My connections only"), ("nobody", "Nobody new")]
    VIS_CHOICES = [("everyone", "Everyone on ProNet"), ("connections", "My connections only")]
    message_privacy = models.CharField(max_length=12, choices=MSG_CHOICES, default="everyone")
    profile_visibility = models.CharField(max_length=12, choices=VIS_CHOICES, default="everyone")
    searchable = models.BooleanField(default=True, help_text="Appear in search and people suggestions")
    show_read_receipts = models.BooleanField(default=True)
    email_notifications = models.BooleanField("Email me about new notifications", default=True)
    auto_reply_enabled = models.BooleanField(default=False)
    auto_reply_text = models.CharField(max_length=300, blank=True)
    WA_VIS = [("connections", "My connections"), ("everyone", "Everyone"), ("hidden", "Nobody (hide the button)")]
    whatsapp = models.CharField(max_length=20, blank=True, help_text="International format, e.g. +923001234567")
    whatsapp_alerts = models.BooleanField(default=False, help_text="Send important notifications to my WhatsApp number")
    whatsapp_visibility = models.CharField(max_length=12, choices=WA_VIS, default="connections")
    # Moderation state (denormalised from moderation.Sanction so every query stays cheap)
    restriction = models.CharField(max_length=8, blank=True, default="", db_index=True)  # "" | limit | suspend | ban
    restricted_until = models.DateTimeField(null=True, blank=True)
    private_profile_views = models.BooleanField("Browse profiles privately", default=False, help_text="Do not tell people when I view their profile")
    country = models.CharField(max_length=2, blank=True)
    timezone = models.CharField(max_length=64, default=settings.TIME_ZONE)
    avatar = models.ImageField(upload_to="avatars/%Y/%m/", blank=True, validators=[validate_image_size])
    banner = models.ImageField(upload_to="banners/%Y/%m/", blank=True, validators=[validate_image_size])

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]
    objects = UserManager()

    class Meta:
        ordering = ["first_name", "last_name"]

    def save(self, *args, **kwargs):
        self.email = (self.email or "").lower()
        if not self.slug:
            base = slugify(f"{self.first_name} {self.last_name}") or slugify(self.email.split("@")[0]) or "member"
            slug, n = base, 1
            while User.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                n += 1
                slug = f"{base}-{n}"
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.email

    @property
    def initials(self):
        parts = [p for p in (self.first_name, self.last_name) if p]
        if not parts:
            return self.email[:1].upper()
        return "".join(p[0] for p in parts[:2]).upper()

    @property
    def avatar_color(self):
        return AVATAR_COLORS[(self.pk or 0) % len(AVATAR_COLORS)]

    def get_absolute_url(self):
        return reverse("accounts:profile", args=[self.slug])

    def get_restriction_label(self):
        return {"limit": "in read-only mode", "suspend": "suspended", "ban": "permanently banned"}.get(self.restriction, "")


class Experience(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="experiences")
    title = models.CharField(max_length=140)
    company = models.CharField(max_length=140)
    location = models.CharField(max_length=120, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False, verbose_name=_("I currently work here"))
    description = models.TextField(max_length=2000, blank=True)
    company_key = models.CharField(max_length=140, blank=True, db_index=True, editable=False)
    logo_url = models.URLField(max_length=400, blank=True)  # company logo picked from suggestions (allow-listed hosts only)

    class Meta:
        ordering = ["-is_current", "-start_date"]

    def save(self, *args, **kwargs):
        from .companies import company_key

        self.company_key = company_key(self.company)
        super().save(*args, **kwargs)

    def clean(self):
        if self.is_current:
            self.end_date = None
        elif not self.end_date:
            raise ValidationError({"end_date": _("Enter an end date or tick \"I currently work here\".")})
        elif self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": _("End date cannot be before the start date.")})

    def __str__(self):
        return f"{self.title} @ {self.company}"


class Education(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="educations")
    school = models.CharField(max_length=160)
    degree = models.CharField(max_length=140, blank=True)
    field_of_study = models.CharField(max_length=140, blank=True)
    start_year = models.PositiveSmallIntegerField(null=True, blank=True)
    end_year = models.PositiveSmallIntegerField(null=True, blank=True)
    logo_url = models.URLField(max_length=400, blank=True)  # university logo picked from suggestions

    class Meta:
        ordering = ["-end_year", "-start_year"]

    def clean(self):
        if self.start_year and self.end_year and self.end_year < self.start_year:
            raise ValidationError({"end_year": _("End year cannot be before the start year.")})

    def __str__(self):
        return f"{self.school} ({self.user})"


class Skill(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="skills")
    name = models.CharField(max_length=60)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="uniq_user_skill")]

    def __str__(self):
        return self.name


class ProfileView(models.Model):
    """Kisi ne profile dekhi. anonymous=True (private browsing) me viewer ka naam nahi dikhta, notification nahi jati."""

    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile_views_made")
    profile = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile_views")
    anonymous = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["profile", "viewer", "created"])]


class CoverImage(models.Model):
    """A saved profile cover picture. The profile shows the one copied into User.banner; the rest stay in the user's cover gallery."""

    MAX_PER_USER = 12

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="covers")
    image = models.ImageField(upload_to="covers/%Y/%m/", validators=[validate_image_size])
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]

    @property
    def is_current(self):
        return bool(self.user.banner) and self.user.banner.name == self.image.name
