from django.contrib import admin

from .models import Conversation, Message

admin.site.register(Conversation)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "sender", "short", "read", "created")

    @admin.display(description="Message")
    def short(self, obj):
        return obj.body[:60]
