from django.contrib import admin

from .models import BlueJob, BlueProfile


@admin.register(BlueProfile)
class BlueProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "trade", "city", "years", "phone", "source", "available")
    list_filter = ("trade", "source", "available")
    search_fields = ("name", "phone", "city")


@admin.register(BlueJob)
class BlueJobAdmin(admin.ModelAdmin):
    list_display = ("title", "trade", "city", "poster", "is_open", "created")
    list_filter = ("trade", "is_open")
