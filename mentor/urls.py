from django.urls import path

from . import views

app_name = "mentor"

urlpatterns = [
    path("", views.mentors, name="list"),
    path("me/", views.me, name="me"),
    path("sessions/", views.bookings, name="bookings"),
    path("sessions/<int:pk>/", views.booking, name="booking"),
    path("sessions/<int:pk>/accept/", views.b_accept, name="accept"),
    path("sessions/<int:pk>/decline/", views.b_decline, name="decline"),
    path("sessions/<int:pk>/cancel/", views.b_cancel, name="cancel"),
    path("sessions/<int:pk>/complete/", views.b_complete, name="complete"),
    path("sessions/<int:pk>/dispute/", views.b_dispute, name="dispute"),
    path("sessions/<int:pk>/rate/", views.b_rate, name="rate"),
    path("<int:user_id>/", views.detail, name="detail"),
]
