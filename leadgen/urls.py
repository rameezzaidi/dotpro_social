from django.urls import path

from . import views

app_name = "leadgen"

urlpatterns = [
    path("leads/", views.dashboard, name="dashboard"),
    path("leads/new/", views.form_edit, name="form_new"),
    path("leads/<int:pk>/", views.inbox, name="inbox"),
    path("leads/<int:pk>/edit/", views.form_edit, name="form_edit"),
    path("leads/<int:pk>/delete/", views.form_delete, name="form_delete"),
    path("leads/<int:pk>/export.csv", views.export_csv, name="export"),
    path("leads/lead/<int:pk>/update/", views.lead_update, name="lead_update"),
    path("leads/lead/<int:pk>/delete/", views.lead_delete, name="lead_delete"),
    path("l/<slug:slug>/", views.public, name="public"),
    path("l/<slug:slug>/thanks/", views.thanks, name="thanks"),
]
