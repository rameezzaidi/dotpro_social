from django.urls import path

from . import views

app_name = "community"
urlpatterns = [
    path("groups/", views.group_list, name="groups"),
    path("groups/new/", views.group_create, name="group_new"),
    path("groups/<slug:slug>/", views.group_detail, name="group"),
    path("groups/<slug:slug>/edit/", views.group_edit, name="group_edit"),
    path("groups/<slug:slug>/join/", views.group_join, name="group_join"),
    path("groups/<slug:slug>/leave/", views.group_leave, name="group_leave"),
    path("groups/<slug:slug>/post/", views.group_post, name="group_post"),
    path("groups/<slug:slug>/members/", views.group_members, name="group_members"),
    path("groups/<slug:slug>/members/<int:member_id>/", views.group_member_action, name="group_member_action"),
    path("pages/<slug:slug>/message/", views.page_message_user, name="page_message_user"),
    path("pages/<slug:slug>/inbox/", views.page_inbox, name="page_inbox"),
    path("pages/<slug:slug>/inbox/<int:thread_id>/", views.page_inbox, name="page_inbox_thread"),
    path("pages/<slug:slug>/admins/", views.page_admins, name="page_admins"),
    path("pages/<slug:slug>/analytics/", views.page_analytics, name="page_analytics"),
]
