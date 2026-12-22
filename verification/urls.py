from django.urls import path

from . import views

app_name = "verification"
urlpatterns = [
    path("verify/", views.status, name="status"),
    path("verify/start/", views.start, name="start"),
    path("verify/<int:pk>/liveness/", views.liveness, name="liveness"),
    path("verify/file/<int:pk>/<str:kind>/", views.file, name="file"),
    path("verify/review/", views.review_list, name="review_list"),
    path("verify/review/<int:pk>/", views.review_detail, name="review_detail"),
    path("verify/review/<int:pk>/action/", views.review_action, name="review_action"),
]
