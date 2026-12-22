from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class CollabProject(models.Model):
    STAGES = [("idea", _("Idea")), ("building", _("Building")), ("launched", _("Launched"))]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="collab_projects")
    title = models.CharField(_("Project / startup name"), max_length=140)
    pitch = models.CharField(_("One-line pitch"), max_length=200, blank=True)
    description = models.TextField(_("Description"), max_length=4000, blank=True)
    stage = models.CharField(_("Stage"), max_length=10, choices=STAGES, default="idea")
    looking_for = models.CharField(_("Looking for (roles/skills, comma separated)"), max_length=200, blank=True)
    is_open = models.BooleanField(_("Open to new members"), default=True)
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, through="Member", related_name="collabs")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("collab:detail", args=[self.pk])

    @property
    def roles(self):
        return [x.strip() for x in self.looking_for.split(",") if x.strip()]


class Member(models.Model):
    project = models.ForeignKey(CollabProject, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    role = models.CharField(max_length=60, blank=True)
    joined = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="uniq_member")]
        ordering = ["joined"]


class JoinRequest(models.Model):
    STATUSES = [("pending", _("Pending")), ("accepted", _("Accepted")), ("declined", _("Declined"))]
    project = models.ForeignKey(CollabProject, on_delete=models.CASCADE, related_name="requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    message = models.TextField(_("Why do you want to join? What can you contribute?"), max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="uniq_join_request")]


class Task(models.Model):
    COLUMNS = [("todo", _("To do")), ("doing", _("In progress")), ("done", _("Done"))]
    project = models.ForeignKey(CollabProject, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=160)
    column = models.CharField(max_length=6, choices=COLUMNS, default="todo")
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created"]


class Update(models.Model):
    project = models.ForeignKey(CollabProject, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.TextField(max_length=1500)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
