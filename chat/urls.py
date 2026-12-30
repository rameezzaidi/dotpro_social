from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("unread/", views.unread, name="unread"),
    path("dock/", views.dock_list, name="dock_list"),
    path("dock/with/<int:user_id>/", views.dock_thread, name="dock_thread"),
    path("share-targets/", views.share_targets, name="share_targets"),
    path("share/<int:post_id>/", views.share, name="share"),
    path("with/<int:user_id>/", views.thread, name="thread"),
    path("with/<int:user_id>/send/", views.send, name="send"),
    path("with/<int:user_id>/poll/", views.poll, name="poll"),
    path("with/<int:user_id>/location/", views.send_location, name="send_location"),
    path("with/<int:user_id>/accept/", views.accept, name="accept"),
    path("with/<int:user_id>/ignore/", views.ignore, name="ignore"),
    path("file/<int:pk>/", views.attachment, name="attachment"),
    path("with/<int:user_id>/archive/", views.archive, name="archive"),
]
