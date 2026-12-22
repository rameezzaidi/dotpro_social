from django.conf import settings
from django.db import models


class AIRun(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_runs")
    tool = models.CharField(max_length=30)
    prompt = models.TextField(blank=True)
    output = models.TextField()
    used_api = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
