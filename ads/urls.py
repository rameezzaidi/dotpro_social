from django.urls import path

from . import views

app_name = "ads"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("new/", views.new, name="new"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/<str:action>/", views.status, name="status"),
    path("<int:pk>/budget/add/", views.add_budget, name="add_budget"),
    path("c/<int:pk>/", views.click, name="click"),
    path("h/<int:pk>/", views.hide, name="hide"),
]
