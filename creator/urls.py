from django.urls import path

from . import views

app_name = "creator"

urlpatterns = [
    path("", views.hub, name="hub"),
    path("wallet/topup/", views.topup, name="topup"),
    path("wallet/pay/return/", views.pay_return, name="pay_return"),
    path("wallet/pay/manual/", views.pay_manual, name="pay_manual"),
    path("wallet/stripe/webhook/", views.stripe_webhook, name="stripe_webhook"),
    path("wallet/payout/", views.payout, name="payout"),
    path("store/", views.store, name="store"),
    path("store/new/", views.product_form, name="product_new"),
    path("store/<int:pk>/", views.product_detail, name="product"),
    path("store/<int:pk>/edit/", views.product_form, name="product_edit"),
    path("store/<int:pk>/buy/", views.product_buy, name="buy"),
    path("campaigns/new/", views.campaign_new, name="campaign_new"),
    path("campaigns/<int:pk>/", views.campaign_detail, name="campaign"),
    path("campaigns/<int:pk>/donate/", views.campaign_donate, name="campaign_donate"),
    path("campaigns/<int:pk>/close/", views.campaign_close, name="campaign_close"),
    path("tip/<int:user_id>/", views.tip, name="tip"),
]
