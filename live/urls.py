from django.urls import path

from . import rtc, views

app_name = "live"
urlpatterns = [
    path("", views.live_home, name="home"),
    path("new/", views.live_new, name="new"),
    path("<int:pk>/", views.live_detail, name="detail"),
    path("<int:pk>/start/", views.live_start, name="start"),
    path("<int:pk>/end/", views.live_end, name="end"),
    path("<int:pk>/cancel/", views.live_cancel, name="cancel"),
    path("<int:pk>/remind/", views.live_rsvp, name="rsvp"),
    path("<int:pk>/rtc/join/", rtc.join, name="rtc_join"),
    path("<int:pk>/rtc/poll/", rtc.poll, name="rtc_poll"),
    path("<int:pk>/rtc/signal/", rtc.signal, name="rtc_signal"),
    path("<int:pk>/rtc/chat/", rtc.chat, name="rtc_chat"),
    path("<int:pk>/rtc/hand/", rtc.hand, name="rtc_hand"),
    path("<int:pk>/rtc/role/", rtc.role, name="rtc_role"),
    path("<int:pk>/rtc/leave/", rtc.leave, name="rtc_leave"),
]
