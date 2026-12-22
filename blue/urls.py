from django.urls import path

from . import views

app_name = "blue"

urlpatterns = [
    path("", views.jobs, name="jobs"),
    path("job/<int:pk>/", views.job, name="job"),
    path("job/<int:pk>/close/", views.job_close, name="job_close"),
    path("post/", views.job_new, name="post"),
    path("workers/", views.workers, name="workers"),
    path("me/", views.me, name="me"),
    path("wa/webhook/", views.webhook, name="webhook"),
]
