from django.contrib import admin, messages

from notifications.services import notify

from . import payments
from .models import Campaign, CampaignDonation, PaymentOrder, PayoutRequest, Product, Purchase, Tip, Transaction, Wallet


@admin.register(PayoutRequest)
class PayoutAdmin(admin.ModelAdmin):
    list_display = ("user", "amount", "method", "status", "created")
    list_filter = ("status",)


@admin.register(PaymentOrder)
class PaymentOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "provider", "amount", "currency", "status", "method", "reference", "created")
    list_filter = ("status", "provider")
    search_fields = ("user__email", "reference", "external_id")
    actions = ["approve", "reject"]

    @admin.action(description="Approve selected manual payments (credit wallet)")
    def approve(self, request, queryset):
        n = 0
        for o in queryset.filter(provider=PaymentOrder.MANUAL, status__in=[PaymentOrder.REVIEW, PaymentOrder.PENDING]):
            _, changed = payments.mark_paid(o.pk, note=f"{o.method or 'Manual'} payment {o.reference}")
            n += int(changed)
            if changed:
                notify(o.user, request.user, "wallet_credited", link="/creator/", note=f"{o.amount} {o.currency.upper()}")
        self.message_user(request, f"{n} payment(s) approved and credited.", messages.SUCCESS)

    @admin.action(description="Reject selected manual payments")
    def reject(self, request, queryset):
        todo = list(queryset.filter(provider=PaymentOrder.MANUAL, status=PaymentOrder.REVIEW).select_related("user"))
        n = queryset.filter(pk__in=[o.pk for o in todo]).update(status=PaymentOrder.REJECTED)
        for o in todo:
            notify(o.user, request.user, "payment_rejected", link="/creator/", note=f"{o.amount} {o.currency.upper()}")
        self.message_user(request, f"{n} payment(s) rejected.", messages.WARNING)


for m in (Wallet, Transaction, Product, Purchase, Tip, Campaign, CampaignDonation):
    admin.site.register(m)
