from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class GapReport(models.Model):
    """Career Gap Detector result: desired role vs my skills."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gap_reports")
    target = models.CharField(max_length=160)
    job = models.ForeignKey("careers.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    required = models.TextField(blank=True)   # comma separated
    matched = models.TextField(blank=True)
    missing = models.TextField(blank=True)
    percent = models.PositiveSmallIntegerField(default=0)
    plan = models.TextField(blank=True)
    used_api = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]

    @property
    def matched_list(self):
        return [s for s in self.matched.split(",") if s]

    @property
    def missing_list(self):
        return [s for s in self.missing.split(",") if s]


class InterviewSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="interviews")
    role = models.CharField(max_length=160)
    job = models.ForeignKey("careers.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    total = models.PositiveSmallIntegerField(default=5)
    finished = models.BooleanField(default=False)
    communication = models.PositiveSmallIntegerField(default=0)
    technical = models.PositiveSmallIntegerField(default=0)
    problem_solving = models.PositiveSmallIntegerField(default=0)
    overall = models.PositiveSmallIntegerField(default=0)
    summary = models.TextField(blank=True)
    used_api = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]


class InterviewAnswer(models.Model):
    session = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name="answers")
    order = models.PositiveSmallIntegerField()
    category = models.CharField(max_length=20, default="general")
    question = models.TextField()
    answer = models.TextField(blank=True)
    answered = models.BooleanField(default=False)
    communication = models.PositiveSmallIntegerField(default=0)
    technical = models.PositiveSmallIntegerField(default=0)
    problem_solving = models.PositiveSmallIntegerField(default=0)
    feedback = models.TextField(blank=True)

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["session", "order"], name="uniq_session_order")]

    @property
    def score(self):
        return round((self.communication + self.technical + self.problem_solving) / 3)


class Boost(models.Model):
    """Free post boost: a limited number per month, pushes the post into more 'For you' feeds for a while."""

    post = models.ForeignKey("feed.Post", on_delete=models.CASCADE, related_name="boosts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="boosts")
    starts = models.DateTimeField(default=timezone.now, db_index=True)
    ends = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-starts"]

    @property
    def is_active(self):
        return self.starts <= timezone.now() < self.ends

    @staticmethod
    def default_end():
        return timezone.now() + timedelta(hours=settings.BOOST_HOURS)


class GithubAccount(models.Model):
    """A member's GitHub identity. `verified` means ownership was proven: by a code in the GitHub bio, or by GitHub sign-in (OAuth).
    No GitHub token is ever stored; only public profile data."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="github")
    login = models.CharField(max_length=40)
    github_id = models.BigIntegerField(null=True, blank=True)
    name = models.CharField(max_length=120, blank=True)
    avatar_url = models.CharField(max_length=300, blank=True)
    html_url = models.CharField(max_length=200, blank=True)
    public_repos = models.PositiveIntegerField(default=0)
    followers = models.PositiveIntegerField(default=0)
    stars = models.PositiveIntegerField(default=0)
    top_languages = models.CharField(max_length=160, blank=True)
    verified = models.BooleanField(default=False)
    method = models.CharField(max_length=8, blank=True)   # "code" or "oauth"
    verify_code = models.CharField(max_length=24, blank=True)
    synced = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["github_id"], condition=models.Q(verified=True), name="uniq_verified_github_id")]

    def __str__(self):
        return f"{self.user} -> github.com/{self.login}"
