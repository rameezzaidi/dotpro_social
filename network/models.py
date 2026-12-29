from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Connection(models.Model):
    PENDING = "pending"
    ACCEPTED = "accepted"
    STATUS_CHOICES = [(PENDING, "Pending"), (ACCEPTED, "Accepted")]

    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="connections_sent")
    receiver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="connections_received")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING, db_index=True)
    created = models.DateTimeField(auto_now_add=True)
    responded = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(fields=["sender", "receiver"], name="uniq_connection_pair"),
            models.CheckConstraint(condition=~Q(sender=F("receiver")), name="no_self_connection"),
        ]

    def __str__(self):
        return f"{self.sender} -> {self.receiver} ({self.status})"


class Birthday(models.Model):
    """Day and month only: the birth year is never asked for or stored."""

    VISIBILITY = [("connections", "My connections"), ("hidden", "Only me")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="birthday")
    day = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField(db_index=True)
    visibility = models.CharField(max_length=12, choices=VISIBILITY, default="connections")

    def __str__(self):
        return f"{self.user} {self.day}/{self.month}"


class BirthdayWish(models.Model):
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="birthday_wishes_sent")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="birthday_wishes")
    message = models.CharField(max_length=300)
    year = models.PositiveSmallIntegerField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["sender", "recipient", "year"], name="uniq_birthday_wish_per_year")]

    def __str__(self):
        return f"{self.sender} -> {self.recipient} ({self.year})"
