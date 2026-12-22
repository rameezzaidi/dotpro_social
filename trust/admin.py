from django.contrib import admin

from .models import ExperienceConfirmation, Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("subject", "reviewer", "kind", "rating", "hidden", "created")
    list_filter = ("kind", "hidden")
    actions = ["hide", "unhide"]

    def hide(self, request, qs):
        qs.update(hidden=True)

    def unhide(self, request, qs):
        qs.update(hidden=False)


admin.site.register(ExperienceConfirmation)
