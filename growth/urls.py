from django.urls import path

from . import views

app_name = "growth"

urlpatterns = [
    path("", views.home, name="home"),
    path("people/", views.smart_connections, name="people"),
    path("gap/", views.gap_home, name="gap"),
    path("gap/<int:pk>/", views.gap_detail, name="gap_detail"),
    path("interview/", views.interview_home, name="interview"),
    path("interview/<int:pk>/", views.interview_step, name="interview_step"),
    path("interview/<int:pk>/result/", views.interview_result, name="interview_result"),
    path("github/", views.github_import, name="github"),
    path("github/account/", views.github_account, name="github_account"),
    path("github/oauth/", views.github_oauth_start, name="github_oauth"),
    path("github/oauth/callback/", views.github_oauth_callback, name="github_oauth_callback"),
    path("boost/<int:post_id>/", views.boost_post, name="boost"),
    path("boosts/", views.boosts, name="boosts"),
    path("invite/", views.invite, name="invite"),
]
