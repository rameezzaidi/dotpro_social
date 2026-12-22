from django.urls import path

from . import views

app_name = "moderation"
urlpatterns = [
    # members
    path("report/<str:kind>/<int:pk>/", views.report, name="report"),
    path("reports/mine/", views.my_reports, name="my_reports"),
    path("block/<int:user_id>/", views.block, name="block"),
    path("unblock/<int:user_id>/", views.unblock, name="unblock"),
    path("blocked/", views.blocked_list, name="blocked"),
    path("account/restricted/", views.restricted, name="restricted"),
    path("account/appeal/<int:sanction_id>/", views.appeal_create, name="appeal_create"),
    path("account/warning/<int:pk>/ack/", views.warning_ack, name="warning_ack"),
    path("moderation/evidence/<int:pk>/", views.evidence, name="evidence"),
    # moderators (is_staff)
    path("moderation/", views.dashboard, name="dashboard"),
    path("moderation/reports/", views.report_list, name="report_list"),
    path("moderation/reports/<int:pk>/", views.report_detail, name="report_detail"),
    path("moderation/reports/<int:pk>/decide/", views.report_decide, name="report_decide"),
    path("moderation/users/", views.user_list, name="user_list"),
    path("moderation/users/<int:pk>/", views.user_detail, name="user_detail"),
    path("moderation/users/<int:pk>/sanction/", views.user_sanction, name="user_sanction"),
    path("moderation/sanctions/<int:pk>/lift/", views.sanction_lift, name="sanction_lift"),
    path("moderation/appeals/", views.appeal_list, name="appeal_list"),
    path("moderation/appeals/<int:pk>/", views.appeal_detail, name="appeal_detail"),
    path("moderation/appeals/<int:pk>/decide/", views.appeal_decide, name="appeal_decide"),
    path("moderation/log/", views.log_list, name="log_list"),
]
