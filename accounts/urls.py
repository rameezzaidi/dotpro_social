from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views, views_social

app_name = "accounts"

urlpatterns = [
    path("login/", views.EmailLoginView.as_view(), name="login"),
    path("register/", views.register, name="register"),
    path("logout/", views.logout_view, name="logout"),
    path("password/forgot/", auth_views.PasswordResetView.as_view(template_name="accounts/password_reset.html", email_template_name="accounts/email/password_reset.txt", subject_template_name="accounts/email/password_reset_subject.txt", success_url=reverse_lazy("accounts:password_reset_done")), name="password_reset"),
    path("password/forgot/sent/", auth_views.PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(template_name="accounts/password_reset_confirm.html", success_url=reverse_lazy("accounts:password_reset_complete")), name="password_reset_confirm"),
    path("password/reset/done/", auth_views.PasswordResetCompleteView.as_view(template_name="accounts/password_reset_complete.html"), name="password_reset_complete"),
    path("auth/google/", views_social.google_start, name="google_start"),
    path("auth/google/callback/", views_social.google_callback, name="google_callback"),
    path("in/<slug:slug>/", views.profile_detail, name="profile"),
    path("me/settings/", views.preferences, name="preferences"),
    path("me/privacy/", views.privacy, name="privacy"),
    path("me/edit/", views.profile_edit, name="profile_edit"),
    path("me/cv/", views.cv_builder, name="cv"),
    path("me/cv/pdf/", views.cv_pdf, name="cv_pdf"),
    path("me/cv/import/", views.cv_import, name="cv_import"),
    path("me/cv/save/", views.cv_save, name="cv_save"),
    path("me/cv/publish/", views.cv_publish, name="cv_publish"),
    path("me/cv/boost/", views.cv_boost, name="cv_boost"),
    path("cv/<int:user_id>/", views.cv_view, name="cv_view"),
    path("cv/<int:user_id>/pdf/", views.cv_view_pdf, name="cv_view_pdf"),
    path("me/covers/", views.covers, name="covers"),
    path("me/covers/clear/", views.cover_clear, name="cover_clear"),
    path("me/covers/<int:pk>/use/", views.cover_use, name="cover_use"),
    path("me/covers/<int:pk>/delete/", views.cover_delete, name="cover_delete"),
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
