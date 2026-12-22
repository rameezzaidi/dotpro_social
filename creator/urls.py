from django.urls import path

from . import views

app_name = "creator"

urlpatterns = [
    path("", views.hub, name="hub"),
    path("wallet/topup/", views.topup, name="topup"),
    path("wallet/payout/", views.payout, name="payout"),
    path("store/", views.store, name="store"),
    path("store/new/", views.product_form, name="product_new"),
    path("store/<int:pk>/", views.product_detail, name="product"),
    path("store/<int:pk>/edit/", views.product_form, name="product_edit"),
    path("store/<int:pk>/buy/", views.product_buy, name="buy"),
    path("tip/<int:user_id>/", views.tip, name="tip"),
]
