"""Donation campaigns on profiles. Only identity-verified members may run one. Card (Stripe) or wallet; the owner gets the amount minus the platform fee."""
from decimal import Decimal

from django.conf import settings
from django.db import DatabaseError, transaction
from django.db.models import Count, Sum
from django.utils import timezone

from articles.donations import CENT, DonationError, clean_amount, maximum, minimum, presets, symbol  # noqa: F401
from notifications.services import notify

from . import services as wallet
from .models import Campaign, CampaignDonation


def can_run(user):
    return bool(user.is_authenticated and user.is_active and user.is_verified)


def active_count(user):
    return Campaign.objects.filter(owner=user, status=Campaign.ACTIVE).count()


def create(user, title, story, goal, ends=None):
    if not can_run(user):
        raise DonationError("Only verified members can start a donation campaign.")
    if active_count(user) >= Campaign.MAX_ACTIVE:
        raise DonationError(f"You can run {Campaign.MAX_ACTIVE} campaigns at a time. Close one first.")
    return Campaign.objects.create(owner=user, title=title, story=story, goal=goal, ends=ends)


def _check(campaign, donor):
    if not campaign.owner.is_active or not campaign.owner.is_verified:
        raise DonationError("This campaign is not accepting donations.")
    if not campaign.is_open:
        raise DonationError("This campaign has ended.")
    if campaign.owner_id == donor.id:
        raise DonationError("You cannot donate to your own campaign.")


def _new(campaign, donor, amount, method, message, anonymous):
    fee, _net = wallet.split(amount)
    return CampaignDonation.objects.create(
        campaign=campaign, donor=donor, amount=amount, fee=fee, currency=settings.PAYMENT_CURRENCY,
        method=method, message=(message or "")[:140], anonymous=bool(anonymous))


def _settle(d):
    fee, net = wallet.split(d.amount)
    owner = d.campaign.owner
    wallet._credit(owner, net)
    who = "Someone" if d.anonymous else d.donor.full_name
    wallet._tx(owner, "camp_donation", net, fee=fee, note=f"{who}: {d.campaign.title}"[:200])
    d.status = CampaignDonation.PAID
    d.paid_at = timezone.now()
    d.save(update_fields=["status", "paid_at", "fee"])
    notify(owner, d.donor, "tip", link=d.campaign.get_absolute_url(), note=d.campaign.title[:100])


@transaction.atomic
def pay_from_wallet(campaign, donor, amount, message="", anonymous=False):
    _check(campaign, donor)
    amount = clean_amount(amount)
    try:
        wallet._debit(donor, amount)
    except wallet.WalletError:
        raise DonationError("Not enough wallet balance. Add money to your wallet first.")
    wallet._tx(donor, "camp_donation", -amount, note=f"Donation: {campaign.title}"[:200])
    d = _new(campaign, donor, amount, "wallet", message, anonymous)
    _settle(d)
    return d


def start_card(campaign, donor, amount, message, anonymous, success_url, cancel_url):
    import requests

    _check(campaign, donor)
    amount = clean_amount(amount)
    d = _new(campaign, donor, amount, "card", message, anonymous)
    data = {
        "mode": "payment", "success_url": success_url, "cancel_url": cancel_url, "client_reference_id": f"c{d.pk}",
        "customer_email": donor.email, "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": d.currency,
        "line_items[0][price_data][unit_amount]": str(int(amount * 100)),
        "line_items[0][price_data][product_data][name]": f"Support: {campaign.title[:80]}",
        "metadata[campaign_donation_id]": str(d.pk),
    }
    r = requests.post("https://api.stripe.com/v1/checkout/sessions", data=data, auth=(settings.STRIPE_SECRET_KEY, ""), timeout=15)
    body = r.json()
    if r.status_code != 200 or "url" not in body:
        d.status = CampaignDonation.FAILED
        d.save(update_fields=["status"])
        raise DonationError("The payment provider could not start the payment. Please try again.")
    d.external_id = body["id"]
    d.save(update_fields=["external_id"])
    return body["url"]


@transaction.atomic
def mark_card_paid(donation_id, session):
    d = CampaignDonation.objects.select_for_update().select_related("campaign", "campaign__owner", "donor").get(pk=donation_id, method="card")
    if d.status == CampaignDonation.PAID:
        return False
    total = session.get("amount_total")
    if (d.external_id and session.get("id") != d.external_id) or (total is not None and (Decimal(total) / 100).quantize(CENT) != d.amount):
        d.status = CampaignDonation.FAILED
        d.save(update_fields=["status"])
        return False
    _settle(d)
    return True


def stats(campaign):
    """Raised so far, supporter count and progress %."""
    agg = campaign.donations.filter(status=CampaignDonation.PAID).aggregate(t=Sum("amount"), n=Count("id"))
    raised = agg["t"] or Decimal("0")
    pct = int(min(100, (raised / campaign.goal) * 100)) if campaign.goal else 0
    return {"raised": raised, "count": agg["n"] or 0, "percent": pct}


def for_profile(owner):
    """Open campaigns shown on a profile (empty if the owner is not verified or tables are missing)."""
    if not owner.is_verified:
        return []
    try:
        out = []
        for c in Campaign.objects.filter(owner=owner, status=Campaign.ACTIVE):
            if c.is_open:
                c.stat = stats(c)
                out.append(c)
        return out
    except DatabaseError:
        return []
