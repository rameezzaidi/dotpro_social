from django.urls import path

from . import views

app_name = "trust"

urlpatterns = [
    path("", views.home, name="home"),
    path("passport/<slug:slug>/", views.passport, name="passport"),
    path("passport-settings/", views.passport_settings, name="passport_settings"),
    path("gap/<int:job_id>/", views.gap, name="gap"),
    path("score/<slug:slug>/", views.score, name="score"),
    path("experience/<int:pk>/", views.experience, name="experience"),
    path("requests/", views.requests_inbox, name="requests"),
    path("requests/<int:pk>/decide/", views.decide_request, name="decide"),
    path("feedback/", views.feedback_list, name="feedback"),
    path("feedback/<str:kind>/<int:ref_id>/<int:subject_id>/", views.review_form, name="review"),
]
