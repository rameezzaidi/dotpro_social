from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Conversation(models.Model):
    """Do users ke darmiyan ek hi conversation (user1.id < user2.id)."""

    user1 = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    user2 = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    updated = models.DateTimeField(default=timezone.now, db_index=True)
    # Message requests: a first message from a non-connection waits here until the recipient accepts.
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    accepted = models.BooleanField(default=True)
    ignored = models.BooleanField(default=False)
    archived1 = models.BooleanField(default=False)  # archived by user1 / user2 (each side separately)
    archived2 = models.BooleanField(default=False)

    class Meta:
        ordering = ["-updated"]
        constraints = [
            models.UniqueConstraint(fields=["user1", "user2"], name="uniq_conversation_pair"),
            models.CheckConstraint(condition=Q(user1__lt=F("user2")), name="conversation_ordered_pair"),
        ]

    def __str__(self):
        return f"{self.user1_id} <-> {self.user2_id}"

    @classmethod
    def pair(cls, a, b):
        return (a, b) if a.id < b.id else (b, a)

    @classmethod
    def find(cls, a, b):
        u1, u2 = cls.pair(a, b)
        return cls.objects.filter(user1=u1, user2=u2).first()

    @classmethod
    def between(cls, a, b):
        u1, u2 = cls.pair(a, b)
        obj, _ = cls.objects.get_or_create(user1=u1, user2=u2)
        return obj

    def is_archived_by(self, user):
        return self.archived1 if self.user1_id == user.id else self.archived2

    def set_archived(self, user, value):
        field = "archived1" if self.user1_id == user.id else "archived2"
        setattr(self, field, value)
        self.save(update_fields=[field])

    def other(self, user):
        return self.user2 if self.user1_id == user.id else self.user1


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.TextField(max_length=2000, blank=True)
    shared_post = models.ForeignKey("feed.Post", null=True, blank=True, on_delete=models.SET_NULL, related_name="shared_in_messages")
    is_auto = models.BooleanField(default=False)  # sent by the recipient's auto-reply
    read = models.BooleanField(default=False, db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["conversation", "read"])]

    def __str__(self):
        return f"{self.sender_id}: {self.body[:30]}"
