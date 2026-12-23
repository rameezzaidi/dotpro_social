from django.contrib import admin

from .models import LiveRSVP, LiveSession


@admin.register(LiveSession)
class LiveSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "host", "kind", "status", "scheduled_at", "group")
    list_filter = ("status", "kind")
    search_fields = ("title", "host__email")


admin.site.register(LiveRSVP)
