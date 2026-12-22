from django.urls import path

from . import views

app_name = "network"

urlpatterns = [
    path("", views.index, name="index"),
    path("connect/<int:user_id>/", views.connect, name="connect"),
    path("respond/<int:pk>/<str:action>/", views.respond, name="respond"),
    path("withdraw/<int:pk>/", views.withdraw, name="withdraw"),
    path("remove/<int:user_id>/", views.remove, name="remove"),
]
