from django.urls import path

from . import views

app_name = "careers"

urlpatterns = [
    path("alerts/", views.job_alerts, name="alerts"),
    path("alerts/<int:pk>/<str:action>/", views.job_alert_action, name="alert_action"),
    path("jobs/", views.job_list, name="jobs"),
    path("jobs/new/", views.job_form, name="job_new"),
    path("jobs/mine/", views.my_jobs, name="my_jobs"),
    path("jobs/<int:pk>/", views.job_detail, name="job"),
    path("jobs/<int:pk>/edit/", views.job_form, name="job_edit"),
    path("jobs/<int:pk>/save/", views.job_toggle_save, name="job_save"),
    path("jobs/<int:pk>/toggle/", views.job_toggle_open, name="job_toggle"),
    path("jobs/<int:pk>/applicants/", views.job_applicants, name="applicants"),
    path("jobs/<int:pk>/candidates/", views.job_candidates, name="candidates"),
    path("shortlist/", views.shortlist, name="shortlist"),
    path("shortlist/<int:user_id>/toggle/", views.shortlist_toggle, name="shortlist_toggle"),
    path("applications/", views.my_applications, name="my_applications"),
    path("applications/<int:pk>/status/", views.application_status, name="application_status"),
    path("applications/<int:pk>/interview/", views.interview_new, name="interview_new"),
    path("interviews/<int:pk>/respond/", views.interview_respond, name="interview_respond"),
    path("companies/", views.company_list, name="companies"),
    path("companies/new/", views.company_form, name="company_new"),
    path("companies/<slug:slug>/", views.company_detail, name="company"),
    path("companies/<slug:slug>/edit/", views.company_form, name="company_edit"),
    path("companies/<slug:slug>/post/", views.company_post, name="company_post"),
    path("companies/<slug:slug>/follow/", views.company_follow, name="company_follow"),
    path("services/", views.service_list, name="services"),
    path("services/new/", views.service_form, name="service_new"),
    path("services/requests/", views.service_requests, name="service_requests"),
    path("services/my-requests/", views.my_requests, name="my_requests"),
    path("services/requests/<int:pk>/status/", views.request_status, name="request_status"),
    path("services/<int:pk>/", views.service_detail, name="service"),
    path("services/<int:pk>/edit/", views.service_form, name="service_edit"),
]
