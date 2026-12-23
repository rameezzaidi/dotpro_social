from django.urls import path

from . import views

app_name = "live"
urlpatterns = [
    path("", views.live_home, name="home"),
    path("new/", views.live_new, name="new"),
    path("<int:pk>/", views.live_detail, name="detail"),
    path("<int:pk>/start/", views.live_start, name="start"),
    path("<int:pk>/end/", views.live_end, name="end"),
    path("<int:pk>/cancel/", views.live_cancel, name="cancel"),
    path("<int:pk>/remind/", views.live_rsvp, name="rsvp"),
]
