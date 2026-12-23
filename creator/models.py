from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class Wallet(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet")
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))

    def __str__(self):
        return f"{self.user} ({self.balance})"


class Transaction(models.Model):
    KINDS = [
        ("topup", _("Top-up (demo)")), ("topup_paid", _("Wallet top-up")), ("art_donation", _("Article donation")), ("purchase", _("Purchase")), ("sale", _("Sale")),
        ("tip_sent", _("Tip sent")), ("tip_received", _("Tip received")),
        ("payout", _("Payout")), ("payout_refund", _("Payout refund")),
        ("escrow_fund", _("Escrow funded")), ("escrow_release", _("Escrow payment")), ("escrow_refund", _("Escrow refund")),
        ("talent_unlock", _("Talent unlock")), ("result_fee", _("Success fee")),
    ]
    wallet = models.ForeignKey(Wallet, on_delete=models.CASCADE, related_name="transactions")
    kind = models.CharField(max_length=14, choices=KINDS)
    amount = models.DecimalField(max_digits=12, decimal_places=2, help_text="+credit / -debit")
    fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    note = models.CharField(max_length=200, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]


class Product(models.Model):
    KINDS = [("article", _("Article")), ("course", _("Mini course")), ("template", _("Template")), ("ebook", _("E-book / guide"))]
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="products")
    title = models.CharField(_("Title"), max_length=160)
    kind = models.CharField(_("Type"), max_length=10, choices=KINDS, default="article")
    summary = models.CharField(_("Short description (public)"), max_length=300)
    content = models.TextField(_("Full content (shown only after purchase)"), max_length=20000)
    price = models.DecimalField(_("Price (0 = free)"), max_digits=9, decimal_places=2, default=Decimal("0"))
    is_active = models.BooleanField(_("Published"), default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def get_absolute_url(self):
        return reverse("creator:product", args=[self.pk])


class Purchase(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="purchases")
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="purchases")
    price = models.DecimalField(max_digits=9, decimal_places=2)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["product", "buyer"], name="uniq_purchase")]


class Tip(models.Model):
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tips_sent")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tips_received")
    post = models.ForeignKey("feed.Post", null=True, blank=True, on_delete=models.SET_NULL, related_name="tips")
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]


class PayoutRequest(models.Model):
    STATUSES = [("pending", _("Pending")), ("paid", _("Paid")), ("rejected", _("Rejected"))]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payouts")
    amount = models.DecimalField(_("Amount"), max_digits=12, decimal_places=2)
    method = models.CharField(_("Payout method (Bank / JazzCash / Easypaisa)"), max_length=60)
    account = models.CharField(_("Account title / number"), max_length=120)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]


class PaymentOrder(models.Model):
    """A real-money wallet top-up (Stripe checkout or a manual EasyPaisa/JazzCash/bank transfer approved by staff)."""

    STRIPE, MANUAL = "stripe", "manual"
    PENDING, PAID, REVIEW, REJECTED, FAILED = "pending", "paid", "review", "rejected", "failed"
    STATUS = [(PENDING, _("Pending")), (PAID, _("Paid")), (REVIEW, _("Under review")), (REJECTED, _("Rejected")), (FAILED, _("Failed"))]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_orders")
    provider = models.CharField(max_length=10, default=STRIPE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="usd")
    status = models.CharField(max_length=10, choices=STATUS, default=PENDING, db_index=True)
    external_id = models.CharField(max_length=120, blank=True, db_index=True)   # Stripe session id
    reference = models.CharField(max_length=120, blank=True)                    # user's transfer reference
    method = models.CharField(max_length=60, blank=True)
    proof = models.ImageField(upload_to="payment_proofs/%Y/%m/", blank=True)
    note = models.CharField(max_length=200, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created", "-id"]

    def __str__(self):
        return f"{self.user} {self.amount} {self.provider} {self.status}"
