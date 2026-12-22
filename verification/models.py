from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models import Q
from django.urls import reverse

# ID documents, selfies and videos are NEVER stored under MEDIA_ROOT (which is web-served).
def private_storage():
    if getattr(settings, "S3_ENABLED", False):
        from storages.backends.s3 import S3Storage
        return S3Storage(**settings.PRIVATE_S3_OPTIONS)
    return FileSystemStorage(location=str(settings.PRIVATE_MEDIA_ROOT), base_url=None)

DOC_TYPES = [("cnic", "CNIC (national ID)"), ("passport", "Passport"), ("license", "Driving licence")]


def _build(instance, filename, kind):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"verification/{instance.user_id}/{instance.pk or 'new'}_{kind}.{ext[:5]}"


def doc_path(instance, filename):
    return _build(instance, filename, "doc")


def selfie_path(instance, filename):
    return _build(instance, filename, "selfie")


def video_path(instance, filename):
    return _build(instance, filename, "video")


class IdentityVerification(models.Model):
    STATUS = [("draft", "Draft"), ("pending", "Pending review"), ("approved", "Approved"), ("rejected", "Rejected")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="verifications")
    doc_type = models.CharField(max_length=10, choices=DOC_TYPES)
    id_hash = models.CharField(max_length=64, db_index=True)  # HMAC of the normalised number; the number itself is never stored
    id_last4 = models.CharField(max_length=4)
    document = models.FileField(storage=private_storage, upload_to=doc_path, blank=True)
    selfie = models.FileField(storage=private_storage, upload_to=selfie_path, blank=True)
    video = models.FileField(storage=private_storage, upload_to=video_path, blank=True)
    challenge = models.JSONField(default=list)         # server-chosen random steps, e.g. ["straight","left","up","right"]
    challenge_token = models.CharField(max_length=200, blank=True)
    challenge_issued = models.DateTimeField(null=True, blank=True)
    liveness = models.JSONField(default=dict, blank=True)  # what the browser reported for each step
    status = models.CharField(max_length=10, choices=STATUS, default="draft")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_note = models.CharField(max_length=300, blank=True)
    files_purged = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    submitted = models.DateTimeField(null=True, blank=True)
    reviewed = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            # One ID number can be pending/approved for only ONE account; a rejected attempt frees it.
            models.UniqueConstraint(fields=["id_hash"], condition=Q(status__in=["pending", "approved"]), name="uniq_active_id_hash"),
            # One account can have only one pending/approved verification.
            models.UniqueConstraint(fields=["user"], condition=Q(status__in=["pending", "approved"]), name="uniq_active_user_verification"),
        ]

    def __str__(self):
        return f"{self.user} {self.doc_type} ****{self.id_last4} ({self.status})"

    def get_absolute_url(self):
        return reverse("verification:review_detail", args=[self.pk])
