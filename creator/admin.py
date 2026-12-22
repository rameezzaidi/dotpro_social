from django.contrib import admin

from .models import PayoutRequest, Product, Purchase, Tip, Transaction, Wallet


@admin.register(PayoutRequest)
class PayoutAdmin(admin.ModelAdmin):
    list_display = ("user", "amount", "method", "status", "created")
    list_filter = ("status",)


for m in (Wallet, Transaction, Product, Purchase, Tip):
    admin.site.register(m)
