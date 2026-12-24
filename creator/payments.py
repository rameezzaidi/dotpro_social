"""Real wallet top-ups: Stripe Checkout (hosted page + signed webhook) or manual transfers approved by staff."""
import hashlib
import hmac
import time
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import services
from .models import PaymentOrder

CENT = Decimal("0.01")
MAX_TOPUP = Decimal("100000")


def stripe_enabled():
    return bool(settings.STRIPE_SECRET_KEY)


def manual_methods():
    return [m.strip() for m in settings.MANUAL_PAY_DETAILS.split("|") if m.strip()]


def real_payments_on():
    return stripe_enabled() or bool(manual_methods())


def demo_topup_allowed():
    """Free demo credit is only available while no real gateway is configured."""
    return not real_payments_on()


def clean_amount(value):
    try:
        amount = Decimal(value).quantize(CENT)
    except Exception:
        raise services.WalletError("Invalid amount")
    if not amount.is_finite() or amount <= 0 or amount > MAX_TOPUP:
        raise services.WalletError("Invalid amount")
    return amount


def create_stripe_checkout(user, amount, success_url, cancel_url):
    import requests

    amount = clean_amount(amount)
    order = PaymentOrder.objects.create(user=user, provider=PaymentOrder.STRIPE, amount=amount, currency=settings.PAYMENT_CURRENCY)
    data = {
        "mode": "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": str(order.pk),
        "customer_email": user.email,
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": order.currency,
        "line_items[0][price_data][unit_amount]": str(int(amount * 100)),
        "line_items[0][price_data][product_data][name]": "ProNet wallet top-up",
        "metadata[order_id]": str(order.pk),
    }
    r = requests.post("https://api.stripe.com/v1/checkout/sessions", data=data, auth=(settings.STRIPE_SECRET_KEY, ""), timeout=15)
    body = r.json()
    if r.status_code != 200 or "url" not in body:
        order.status = PaymentOrder.FAILED
        order.note = (body.get("error", {}).get("message") or "Stripe error")[:200]
        order.save(update_fields=["status", "note"])
        raise services.WalletError("The payment provider could not start the payment. Please try again.")
    order.external_id = body["id"]
    order.save(update_fields=["external_id"])
    return body["url"]


def verify_stripe_signature(payload: bytes, header: str, secret: str, tolerance=300, now=None):
    """Stripe-Signature: t=timestamp,v1=hexdigest[,v1=...]"""
    if not secret or not header:
        return False
    parts = [p.split("=", 1) for p in header.split(",") if "=" in p]
    ts = next((v for k, v in parts if k == "t"), None)
    sigs = [v for k, v in parts if k == "v1"]
    if not ts or not sigs or not ts.isdigit():
        return False
    if abs((now or time.time()) - int(ts)) > tolerance:
        return False
    expected = hmac.new(secret.encode(), ts.encode() + b"." + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in sigs)


@transaction.atomic
def mark_paid(order_id, note="", expected_amount=None):
    """Credit the wallet exactly once, however many times this is called."""
    order = PaymentOrder.objects.select_for_update().get(pk=order_id)
    if order.status == PaymentOrder.PAID:
        return order, False
    if expected_amount is not None and Decimal(expected_amount).quantize(CENT) != order.amount:
        order.status = PaymentOrder.FAILED
        order.note = "Amount mismatch"
        order.save(update_fields=["status", "note"])
        return order, False
    services._credit(order.user, order.amount)
    services._tx(order.user, "topup_paid", order.amount, note=note or f"{order.provider} payment #{order.pk}")
    order.status = PaymentOrder.PAID
    order.paid_at = timezone.now()
    order.save(update_fields=["status", "paid_at"])
    return order, True


def handle_stripe_event(event):
    """Returns True when the event changed something."""
    if event.get("type") not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        return False
    obj = event.get("data", {}).get("object", {})
    if obj.get("payment_status") != "paid":
        return False
    meta = obj.get("metadata") or {}
    if str(meta.get("campaign_donation_id", "")).isdigit():
        from .campaigns import mark_card_paid as camp_paid
        from .models import CampaignDonation

        try:
            return camp_paid(int(meta["campaign_donation_id"]), obj)
        except CampaignDonation.DoesNotExist:
            return False
    if str(meta.get("donation_id", "")).isdigit():
        from articles.donations import mark_card_paid
        from articles.models import ArticleDonation

        try:
            return mark_card_paid(int(meta["donation_id"]), obj)
        except ArticleDonation.DoesNotExist:
            return False
    oid = meta.get("order_id") or obj.get("client_reference_id")
    if not oid or not str(oid).isdigit():
        return False
    try:
        order = PaymentOrder.objects.get(pk=int(oid), provider=PaymentOrder.STRIPE)
    except PaymentOrder.DoesNotExist:
        return False
    if obj.get("id") and order.external_id and obj["id"] != order.external_id:
        return False
    total = obj.get("amount_total")
    expected = (Decimal(total) / 100) if total is not None else None
    _, changed = mark_paid(order.pk, note="Stripe payment", expected_amount=expected)
    return changed


class ManualPaymentError(Exception):
    pass


MAX_OPEN_PROOFS = 5


def submit_manual(user, amount, method, reference, proof):
    """Create a manual-payment order for staff review. The same transaction ID can never be claimed twice."""
    from django.contrib.auth import get_user_model

    from notifications.services import notify

    amount = clean_amount(amount)
    reference = " ".join((reference or "").split())
    if not reference:
        raise ManualPaymentError("Enter the transaction ID from your EasyPaisa/JazzCash/bank receipt.")
    live = PaymentOrder.objects.filter(provider=PaymentOrder.MANUAL).exclude(status__in=[PaymentOrder.REJECTED, PaymentOrder.FAILED])
    if live.filter(reference__iexact=reference).exists():
        raise ManualPaymentError("This transaction ID was already submitted. Each payment can be used only once.")
    if live.filter(user=user, status=PaymentOrder.REVIEW).count() >= MAX_OPEN_PROOFS:
        raise ManualPaymentError("You already have several proofs waiting for review. Please wait for them to be checked.")
    order = PaymentOrder.objects.create(user=user, provider=PaymentOrder.MANUAL, amount=amount, currency=settings.PAYMENT_CURRENCY,
                                      status=PaymentOrder.REVIEW, method=method[:60], reference=reference[:120], proof=proof)
    for staff in get_user_model().objects.filter(is_staff=True, is_active=True)[:10]:
        if staff.pk != user.pk:
            notify(staff, user, "payment_review", link="/admin/creator/paymentorder/?status__exact=review", note=f"{order.amount} {order.currency.upper()}")
    return order
