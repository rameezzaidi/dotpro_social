from django.contrib import admin

from .models import Birthday, BirthdayWish, Connection


@admin.register(Connection)
class ConnectionAdmin(admin.ModelAdmin):
    list_display = ("sender", "receiver", "status", "created")
    list_filter = ("status",)
    search_fields = ("sender__email", "receiver__email")


admin.site.register(Birthday)
admin.site.register(BirthdayWish)
