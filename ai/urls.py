from django.urls import path

from . import views

app_name = "ai"

urlpatterns = [
    path("", views.home, name="home"),
    path("<slug:slug>/", views.tool, name="tool"),
]
