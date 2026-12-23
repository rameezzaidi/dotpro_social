from django.contrib import admin

from .models import Comment, Dislike, Like, Post, PostView


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("author", "short", "created")
    search_fields = ("body", "author__email")

    @admin.display(description="Post")
    def short(self, obj):
        return obj.body[:60]


admin.site.register(Comment)
admin.site.register(Like)
admin.site.register(Dislike)
admin.site.register(PostView)
