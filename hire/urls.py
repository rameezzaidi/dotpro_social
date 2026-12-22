from django.urls import path

from . import views

app_name = "hire"

urlpatterns = [
    path("", views.gigs, name="gigs"),
    path("new/", views.gig_new, name="gig_new"),
    path("mine/", views.mine, name="mine"),
    path("gig/<int:pk>/", views.gig_detail, name="gig"),
    path("gig/<int:pk>/bid/", views.proposal_send, name="bid"),
    path("gig/<int:pk>/close/", views.gig_close, name="gig_close"),
    path("proposal/<int:pk>/accept/", views.proposal_accept, name="accept"),
    path("contract/<int:pk>/", views.contract_detail, name="contract"),
    path("contract/<int:pk>/milestones/", views.milestones_set, name="milestones"),
    path("milestone/<int:pk>/fund/", views.ms_fund, name="fund"),
    path("milestone/<int:pk>/submit/", views.ms_submit, name="submit"),
    path("milestone/<int:pk>/release/", views.ms_release, name="release"),
    path("milestone/<int:pk>/revision/", views.ms_revision, name="revision"),
    path("milestone/<int:pk>/refund/", views.ms_refund, name="refund"),
    path("milestone/<int:pk>/dispute/", views.ms_dispute, name="dispute"),
    path("freelance/", views.freelance_me, name="freelance_me"),
    path("freelance/toggle/", views.freelance_toggle, name="freelance_toggle"),
    path("projects/", views.hunt, name="hunt"),
    path("freelancers/", views.freelancers, name="freelancers"),
    path("gig/<int:pk>/invite/<int:user_id>/", views.invite, name="invite"),
    path("results/", views.results, name="results"),
    path("results/new/<int:app_id>/", views.result_new, name="result_new"),
    path("results/<int:pk>/", views.result_detail, name="result"),
    path("results/<int:pk>/<str:action>/", views.result_action, name="result_action"),
    path("talent/", views.talent, name="talent"),
    path("talent/me/", views.talent_me, name="talent_me"),
    path("talent/<int:user_id>/unlock/", views.talent_unlock, name="talent_unlock"),
    path("talent/<int:user_id>/contact/", views.talent_contact, name="talent_contact"),
]
