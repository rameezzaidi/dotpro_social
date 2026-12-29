from django.urls import path

from . import views

app_name = "network"

urlpatterns = [
    path("", views.index, name="index"),
    path("birthdays/", views.birthday_page, name="birthdays"),
    path("birthdays/save/", views.birthday_save, name="birthday_save"),
    path("birthdays/wish/<int:user_id>/", views.birthday_wish, name="birthday_wish"),
    path("connect/<int:user_id>/", views.connect, name="connect"),
    path("respond/<int:pk>/<str:action>/", views.respond, name="respond"),
    path("withdraw/<int:pk>/", views.withdraw, name="withdraw"),
    path("remove/<int:user_id>/", views.remove, name="remove"),
]
