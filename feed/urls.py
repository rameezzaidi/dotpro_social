from django.urls import path

from . import views

app_name = "feed"

urlpatterns = [
    path("", views.home, name="home"),
    path("posts/create/", views.post_create, name="post_create"),
    path("posts/<int:pk>/", views.post_detail, name="post_detail"),
    path("posts/<int:pk>/delete/", views.post_delete, name="post_delete"),
    path("posts/<int:pk>/like/", views.like_toggle, name="like"),
    path("posts/<int:pk>/dislike/", views.dislike_toggle, name="dislike"),
    path("posts/<int:pk>/repost/", views.repost, name="repost"),
    path("posts/<int:pk>/vote/", views.poll_vote, name="poll_vote"),
    path("posts/<int:pk>/likes/", views.post_likes, name="likes"),
    path("posts/<int:pk>/analytics/", views.post_analytics, name="post_analytics"),
    path("posts/<int:pk>/edit/", views.post_edit, name="post_edit"),
    path("posts/<int:pk>/pin/", views.post_pin, name="post_pin"),
    path("posts/<int:pk>/hide/", views.post_hide, name="post_hide"),
    path("posts/<int:pk>/publish/", views.post_publish_now, name="post_publish"),
    path("scheduled/", views.scheduled, name="scheduled"),
    path("comments/<int:pk>/like/", views.comment_like, name="comment_like"),
    path("stories/new/", views.story_new, name="story_new"),
    path("stories/<int:pk>/delete/", views.story_delete, name="story_delete"),
    path("stories/<slug:slug>/", views.story_view, name="story_view"),
    path("tags/", views.tags_explore, name="tags"),
    path("tags/<str:tag>/follow/", views.tag_follow, name="tag_follow"),
    path("reels/", views.reels, name="reels"),
    path("reels/new/", views.reel_create, name="reel_new"),
    path("media/<int:pk>/view/", views.media_view, name="media_view"),
    path("tags/<str:tag>/", views.tag_detail, name="tag"),
    path("mentions/", views.mention_lookup, name="mentions"),
    path("analytics/", views.analytics, name="analytics"),
    path("posts/<int:pk>/comment/", views.comment_add, name="comment"),
    path("comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
]
