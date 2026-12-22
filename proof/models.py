from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from core.utils import validate_image_size


def _rand_path(folder):
    def f(instance, filename):
        import os, uuid
        return "%s/%s%s" % (folder, uuid.uuid4().hex, os.path.splitext(filename)[1].lower()[:6])
    return f


def project_cover_path(instance, filename):
    return _rand_path("projects/covers")(instance, filename)


def project_image_path(instance, filename):
    return _rand_path("projects/gallery")(instance, filename)


def certificate_path(instance, filename):
    return _rand_path("certificates")(instance, filename)


class Project(models.Model):
    """Portfolio item: kaam ka practical saboot."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="projects")
    title = models.CharField(_("Project title"), max_length=140)
    description = models.TextField(_("What did you build / achieve?"), max_length=2000, blank=True)
    url = models.URLField(_("Link (demo, repo, case study)"), blank=True)
    skills = models.CharField(_("Skills used (comma separated)"), max_length=200, blank=True)
    cover = models.ImageField(_("Cover image"), upload_to=project_cover_path, blank=True, validators=[validate_image_size])
    role = models.CharField(_("Your role"), max_length=80, blank=True)
    client = models.CharField(_("Client / company (optional)"), max_length=100, blank=True)
    completed = models.DateField(_("Completed on"), null=True, blank=True)
    featured = models.BooleanField(_("Show first on my profile"), default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-featured", "-created"]

    def get_absolute_url(self):
        return reverse("proof:project", args=[self.pk])

    def skill_list(self):
        return [x.strip() for x in self.skills.split(",") if x.strip()][:10]


class ProjectImage(models.Model):
    """Extra screenshots for a project showcase."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to=project_image_path, validators=[validate_image_size])
    caption = models.CharField(max_length=140, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class Certification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="certifications")
    name = models.CharField(_("Certification name"), max_length=160)
    issuer = models.CharField(_("Issuing organization"), max_length=140, blank=True)
    issued = models.DateField(_("Issue date"), null=True, blank=True)
    credential_url = models.URLField(_("Credential link"), blank=True)
    credential_id = models.CharField(_("Credential ID"), max_length=80, blank=True)
    expires = models.DateField(_("Expiry date (leave empty if it does not expire)"), null=True, blank=True)
    file = models.FileField(_("Certificate image or PDF"), upload_to=certificate_path, blank=True)

    class Meta:
        ordering = ["-issued", "-id"]

    def get_absolute_url(self):
        return reverse("proof:certificate", args=[self.pk])

    @property
    def is_pdf(self):
        return bool(self.file) and self.file.name.lower().endswith(".pdf")

    @property
    def is_expired(self):
        from django.utils import timezone
        return bool(self.expires) and self.expires < timezone.localdate()


class Endorsement(models.Model):
    skill = models.ForeignKey("accounts.Skill", on_delete=models.CASCADE, related_name="endorsements")
    endorser = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["skill", "endorser"], name="uniq_endorsement")]


class Assessment(models.Model):
    slug = models.SlugField(unique=True)
    title = models.CharField(max_length=140)
    skill_name = models.CharField(max_length=60)
    description = models.CharField(max_length=300, blank=True)
    pass_mark = models.PositiveSmallIntegerField(default=70)
    minutes = models.PositiveSmallIntegerField(default=10)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("proof:take", args=[self.slug])


class Question(models.Model):
    ANSWERS = [("a", "A"), ("b", "B"), ("c", "C"), ("d", "D")]
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="questions")
    text = models.TextField()
    a = models.CharField(max_length=240)
    b = models.CharField(max_length=240)
    c = models.CharField(max_length=240)
    d = models.CharField(max_length=240)
    correct = models.CharField(max_length=1, choices=ANSWERS)
    explanation = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["id"]

    def options(self):
        return [("a", self.a), ("b", self.b), ("c", self.c), ("d", self.d)]


class Attempt(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attempts")
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="attempts")
    score = models.PositiveSmallIntegerField()
    passed = models.BooleanField(default=False)
    taken = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-taken"]


class Challenge(models.Model):
    """Practical challenge: company/professional brief deta hai, log kaam submit karte hain, owner review karta hai."""

    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="challenges")
    title = models.CharField(_("Challenge title"), max_length=160)
    brief = models.TextField(_("Brief / what to build"), max_length=4000)
    skill_name = models.CharField(_("Skill it proves"), max_length=60)
    reward = models.CharField(_("Reward (optional, e.g. interview, PKR 5,000)"), max_length=120, blank=True)
    is_open = models.BooleanField(_("Open for submissions"), default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def get_absolute_url(self):
        return reverse("proof:challenge", args=[self.pk])


class Submission(models.Model):
    STATUSES = [("submitted", _("Under review")), ("approved", _("Approved")), ("needs_work", _("Needs work"))]
    challenge = models.ForeignKey(Challenge, on_delete=models.CASCADE, related_name="submissions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    link = models.URLField(_("Link to your work (repo, demo, doc)"))
    notes = models.TextField(_("Notes"), max_length=2000, blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="submitted", db_index=True)
    feedback = models.TextField(max_length=1500, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["challenge", "user"], name="uniq_submission")]


class TestSession(models.Model):
    """One live, server-timed run of a skill test: random question subset, shuffled options, tab-switch counter."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="test_sessions")
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="sessions")
    question_ids = models.JSONField(default=list)
    seed = models.PositiveIntegerField(default=0)
    started = models.DateTimeField(auto_now_add=True)
    deadline = models.DateTimeField()
    switches = models.PositiveSmallIntegerField(default=0)
    finished = models.BooleanField(default=False)

    class Meta:
        ordering = ["-started"]
