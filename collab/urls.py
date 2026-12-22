from django.urls import path

from . import views

app_name = "collab"

urlpatterns = [
    path("", views.project_list, name="list"),
    path("new/", views.project_form, name="new"),
    path("<int:pk>/", views.project_detail, name="detail"),
    path("<int:pk>/edit/", views.project_form, name="edit"),
    path("<int:pk>/leave/", views.leave, name="leave"),
    path("<int:pk>/tasks/add/", views.task_add, name="task_add"),
    path("<int:pk>/updates/add/", views.update_add, name="update_add"),
    path("tasks/<int:pk>/move/", views.task_move, name="task_move"),
    path("requests/<int:pk>/decide/", views.join_decision, name="decide"),
]
