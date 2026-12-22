from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum

from .models import PayoutRequest, Purchase, Tip, Transaction, Wallet

CENT = Decimal("0.01")


class WalletError(Exception):
    pass


def fee_percent():
    return Decimal(str(getattr(settings, "PLATFORM_FEE_PERCENT", 10)))


def split(amount):
    fee = (Decimal(amount) * fee_percent() / 100).quantize(CENT, ROUND_HALF_UP)
    return fee, Decimal(amount) - fee


def wallet_for(user):
    return Wallet.objects.get_or_create(user=user)[0]


def _debit(user, amount):
    w = wallet_for(user)
    updated = Wallet.objects.filter(pk=w.pk, balance__gte=amount).update(balance=F("balance") - amount)
    if not updated:
        raise WalletError("Insufficient balance")
    return w


def _credit(user, amount):
    w = wallet_for(user)
    Wallet.objects.filter(pk=w.pk).update(balance=F("balance") + amount)
    return w


def _tx(user, kind, amount, fee=0, note=""):
    Transaction.objects.create(wallet=wallet_for(user), kind=kind, amount=amount, fee=fee, note=note[:200])


@transaction.atomic
def topup(user, amount):
    """DEMO MODE: real payment gateway (Stripe/JazzCash/Easypaisa) yahan lagega."""
    amount = Decimal(amount).quantize(CENT)
    if amount <= 0 or amount > 100000:
        raise WalletError("Invalid amount")
    _credit(user, amount)
    _tx(user, "topup", amount, note="Demo top-up")


@transaction.atomic
def buy(user, product):
    if product.seller_id == user.id:
        raise WalletError("You own this product")
    if Purchase.objects.filter(product=product, buyer=user).exists():
        return None
    price = product.price
    if price > 0:
        _debit(user, price)
        fee, net = split(price)
        _credit(product.seller, net)
        _tx(user, "purchase", -price, note=product.title)
        _tx(product.seller, "sale", net, fee=fee, note=product.title)
    return Purchase.objects.create(product=product, buyer=user, price=price)


@transaction.atomic
def send_tip(user, recipient, amount, post=None):
    amount = Decimal(amount).quantize(CENT)
    if user.id == recipient.id:
        raise WalletError("You cannot tip yourself")
    if amount <= 0:
        raise WalletError("Invalid amount")
    _debit(user, amount)
    fee, net = split(amount)
    _credit(recipient, net)
    _tx(user, "tip_sent", -amount, note=recipient.full_name)
    _tx(recipient, "tip_received", net, fee=fee, note=user.full_name)
    return Tip.objects.create(sender=user, recipient=recipient, post=post, amount=amount)


@transaction.atomic
def request_payout(user, amount, method, account):
    amount = Decimal(amount).quantize(CENT)
    minimum = Decimal(str(getattr(settings, "MIN_PAYOUT", 500)))
    if amount < minimum:
        raise WalletError(f"Minimum payout is {minimum}")
    _debit(user, amount)
    _tx(user, "payout", -amount, note=method)
    return PayoutRequest.objects.create(user=user, amount=amount, method=method, account=account)


def earnings(user):
    def total(kind):
        return Transaction.objects.filter(wallet__user=user, kind=kind).aggregate(s=Sum("amount"))["s"] or Decimal("0")

    sales, tips = total("sale"), total("tip_received")
    return {"sales": sales, "tips": tips, "total": sales + tips,
            "sold_count": Purchase.objects.filter(product__seller=user).count()}
