from django.contrib import admin

from .models import Appeal, ModLog, Report, Sanction, UserBlock

admin.site.register([Report, Sanction, Appeal, UserBlock])


@admin.register(ModLog)
class ModLogAdmin(admin.ModelAdmin):
    """Audit log is read-only, even in the Django admin."""

    list_display = ("created", "actor", "action", "target", "summary")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
