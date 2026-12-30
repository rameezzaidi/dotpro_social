from django.contrib import admin

from . import services
from .models import AdCampaign, AdDay


@admin.register(AdCampaign)
class AdCampaignAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "objective", "status", "budget", "spent", "starts", "ends")
    list_filter = ("status", "objective")
    search_fields = ("name", "owner__email")
    actions = ["stop_and_refund"]

    @admin.action(description="Stop selected campaigns and refund the unspent budget")
    def stop_and_refund(self, request, qs):
        for c in qs:
            services.finish(c, AdCampaign.STOPPED)


admin.site.register(AdDay)
