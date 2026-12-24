"""Reader -> author donations on articles (min settings.MIN_DONATION). Card via Stripe Checkout, or from the wallet."""
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from creator import services as wallet
from creator.models import Wallet
from notifications.services import notify

from .models import ArticleDonation

CENT = Decimal("0.01")
MAX_DONATION = Decimal("10000")
SYMBOLS = {"usd": "$", "pkr": "Rs ", "eur": "€", "gbp": "£", "aed": "AED "}


def symbol():
    cur = str(settings.PAYMENT_CURRENCY).lower()
    return SYMBOLS.get(cur, cur.upper() + " ")


def presets():
    """Quick-pick amounts shown in the donation box: 1x, 2x, 5x, 10x of the minimum."""
    m = int(minimum())
    return [m, m * 2, m * 5, m * 10]


def maximum():
    return MAX_DONATION * (100 if str(settings.PAYMENT_CURRENCY).lower() == "pkr" else 1)


class DonationError(Exception):
    pass


def minimum():
    return Decimal(str(getattr(settings, "MIN_DONATION", 5)))


def clean_amount(value):
    try:
        amount = Decimal(str(value)).quantize(CENT)
        if not amount.is_finite():      # "NaN" / "Infinity" must never reach a comparison
            raise ValueError
    except Exception:
        raise DonationError("Enter a valid amount.")
    if amount < minimum():
        raise DonationError(f"The minimum donation is {minimum():.0f}.")
    if amount > maximum():
        raise DonationError("That amount is too large.")
    return amount


def _check(article, donor):
    if not article.is_published:
        raise DonationError("This article is not published.")
    if article.author_id == donor.id:
        raise DonationError("You cannot donate to your own article.")
    if not article.author.is_active:
        raise DonationError("This author cannot receive donations.")


def _new(article, donor, amount, method, message, anonymous):
    fee, _net = wallet.split(amount)
    return ArticleDonation.objects.create(
        article=article, donor=donor, author=article.author, amount=amount, fee=fee, currency=settings.PAYMENT_CURRENCY,
        method=method, message=(message or "")[:140], anonymous=bool(anonymous))


def _settle(d):
    """Credit the author's wallet (amount minus platform fee) and tell them. Call once, inside a transaction."""
    fee, net = wallet.split(d.amount)
    wallet._credit(d.author, net)
    donor_name = "Someone" if d.anonymous else d.donor.full_name
    wallet._tx(d.author, "art_donation", net, fee=fee, note=f"{donor_name}: {d.article.title or 'article'}"[:200])
    d.status = ArticleDonation.PAID
    d.paid_at = timezone.now()
    d.save(update_fields=["status", "paid_at", "fee"])
    notify(d.author, d.donor, "tip", link=d.article.get_absolute_url(), note=(d.article.title or "")[:100])


@transaction.atomic
def pay_from_wallet(article, donor, amount, message="", anonymous=False):
    _check(article, donor)
    amount = clean_amount(amount)
    try:
        wallet._debit(donor, amount)
    except wallet.WalletError:
        raise DonationError("Not enough wallet balance. Add money to your wallet first.")
    wallet._tx(donor, "art_donation", -amount, note=f"Donation: {article.title or 'article'}"[:200])
    d = _new(article, donor, amount, "wallet", message, anonymous)
    _settle(d)
    return d


def start_card(article, donor, amount, message, anonymous, success_url, cancel_url):
    import requests

    _check(article, donor)
    amount = clean_amount(amount)
    d = _new(article, donor, amount, "card", message, anonymous)
    data = {
        "mode": "payment", "success_url": success_url, "cancel_url": cancel_url, "client_reference_id": f"d{d.pk}",
        "customer_email": donor.email, "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": d.currency,
        "line_items[0][price_data][unit_amount]": str(int(amount * 100)),
        "line_items[0][price_data][product_data][name]": f"Support the author: {(article.title or 'article')[:80]}",
        "metadata[donation_id]": str(d.pk),
    }
    r = requests.post("https://api.stripe.com/v1/checkout/sessions", data=data, auth=(settings.STRIPE_SECRET_KEY, ""), timeout=15)
    body = r.json()
    if r.status_code != 200 or "url" not in body:
        d.status = ArticleDonation.FAILED
        d.save(update_fields=["status"])
        raise DonationError("The payment provider could not start the payment. Please try again.")
    d.external_id = body["id"]
    d.save(update_fields=["external_id"])
    return body["url"]


@transaction.atomic
def mark_card_paid(donation_id, session):
    """Stripe webhook: credit exactly once; amount and session must match what we created."""
    d = ArticleDonation.objects.select_for_update().select_related("author", "donor", "article").get(pk=donation_id, method="card")
    if d.status == ArticleDonation.PAID:
        return False
    total = session.get("amount_total")
    if (d.external_id and session.get("id") != d.external_id) or (total is not None and (Decimal(total) / 100).quantize(CENT) != d.amount):
        d.status = ArticleDonation.FAILED
        d.save(update_fields=["status"])
        return False
    _settle(d)
    return True
