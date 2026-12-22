from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.EmailLoginView.as_view(), name="login"),
    path("register/", views.register, name="register"),
    path("logout/", views.logout_view, name="logout"),
    path("in/<slug:slug>/", views.profile_detail, name="profile"),
    path("me/settings/", views.preferences, name="preferences"),
    path("me/privacy/", views.privacy, name="privacy"),
    path("me/edit/", views.profile_edit, name="profile_edit"),
    path("me/lookup/<str:kind>/", views.lookup, name="lookup"),
    path("me/skills/add/", views.skill_add, name="skill_add"),
    path("me/skills/<int:pk>/delete/", views.skill_delete, name="skill_delete"),
    path("me/<str:section>/add/", views.section_form, name="section_add"),
    path("me/<str:section>/<int:pk>/edit/", views.section_form, name="section_edit"),
    path("me/<str:section>/<int:pk>/delete/", views.section_delete, name="section_delete"),
    path("search/", views.search, name="search"),
    path("me/views/", views.profile_views, name="profile_views"),
    path("company/", views.company_list, name="companies"),
    path("company/<slug:key>/", views.company_tree, name="company_tree"),
]
