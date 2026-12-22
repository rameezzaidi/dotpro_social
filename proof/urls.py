from django.urls import path

from . import views

app_name = "proof"

urlpatterns = [
    path("tests/", views.assessments, name="assessments"),
    path("tests/<slug:slug>/", views.take, name="take"),
    path("challenges/", views.challenges, name="challenges"),
    path("challenges/new/", views.challenge_form, name="challenge_new"),
    path("challenges/<int:pk>/", views.challenge_detail, name="challenge"),
    path("submissions/<int:pk>/review/", views.review_submission, name="review"),
    path("endorse/<int:skill_id>/", views.endorse, name="endorse"),
    path("project/<int:pk>/", views.project_detail, name="project"),
    path("project/<int:pk>/image/<int:image_id>/delete/", views.project_image_delete, name="project_image_delete"),
    path("certificate/<int:pk>/", views.certificate_detail, name="certificate"),
    path("me/<str:kind>/add/", views.item_form, name="item_add"),
    path("me/<str:kind>/<int:pk>/edit/", views.item_form, name="item_edit"),
    path("me/<str:kind>/<int:pk>/delete/", views.item_delete, name="item_delete"),
]
