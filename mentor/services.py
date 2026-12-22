"""Mentor sessions. Money only moves through creator.Wallet; each step is one atomic transaction."""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from creator import services as wallet
from creator.services import WalletError
from notifications.services import notify

from .models import Booking, MentorProfile

CENT = Decimal("0.01")
AUTO_RELEASE_DAYS = 3
FREE_CANCEL_HOURS = 24


class MentorError(Exception):
    pass


def fee_percent():
    return Decimal(str(getattr(settings, "MENTOR_FEE_PERCENT", 10)))


def _link(b):
    return reverse("mentor:booking", args=[b.pk])


@transaction.atomic
def request_session(mentor_profile, mentee, topic, message, when):
    from moderation.services import is_blocked_between

    if mentee.restriction:
        raise MentorError(_("Your account is restricted right now."))
    if mentor_profile.user_id == mentee.id:
        raise MentorError(_("You cannot book yourself."))
    if not mentor_profile.active or mentor_profile.user.restriction in ("suspend", "ban"):
        raise MentorError(_("This mentor is not taking requests."))
    if is_blocked_between(mentee, mentor_profile.user):
        raise MentorError(_("You cannot book this mentor."))
    if when <= timezone.now() + timedelta(hours=1):
        raise MentorError(_("Choose a time at least one hour from now."))
    price = Decimal(mentor_profile.price)
    try:
        wallet._debit(mentee, price)
    except WalletError:
        raise MentorError(_("Your wallet balance is too low. Add funds first."))
    wallet._tx(mentee, "escrow_fund", -price, note=("Mentor session: %s" % mentor_profile.user.full_name)[:80])
    b = Booking.objects.create(mentor=mentor_profile.user, mentee=mentee, topic=topic[:160], message=message[:1000], when=when, price=price, fee_percent=fee_percent())
    notify(mentor_profile.user, mentee, "mentor_request", link=_link(b), note=topic[:60])
    return b


def _refund(b, actor, status="refunded", kind="mentor_refund"):
    wallet._credit(b.mentee, b.price)
    wallet._tx(b.mentee, "escrow_refund", b.price, note=("Mentor session refund: %s" % b.mentor.full_name)[:80])
    b.status = status
    b.save(update_fields=["status"])
    notify(b.mentee, actor, kind, link=_link(b), note=b.topic[:60])


def _release(b, actor):
    fee = (b.price * b.fee_percent / 100).quantize(CENT, ROUND_HALF_UP)
    net = b.price - fee
    wallet._credit(b.mentor, net)
    wallet._tx(b.mentor, "escrow_release", net, fee=fee, note=("Mentor session: %s" % b.mentee.full_name)[:80])
    b.status = "completed"
    b.save(update_fields=["status"])
    notify(b.mentor, actor, "mentor_paid", link=_link(b), note=str(net))


def _get(pk):
    return Booking.objects.select_related("mentor", "mentee").get(pk=pk)


@transaction.atomic
def accept(booking, mentor, meeting_link):
    b = _get(booking.pk)
    if b.mentor_id != mentor.id or b.status != "requested":
        raise MentorError(_("Not allowed."))
    link = (meeting_link or "").strip()
    if not link:
        raise MentorError(_("Add a meeting link (Google Meet, Zoom or WhatsApp call link)."))
    b.status, b.meeting_link = "accepted", link[:300]
    b.save(update_fields=["status", "meeting_link"])
    notify(b.mentee, mentor, "mentor_accepted", link=_link(b), note=b.topic[:60])


@transaction.atomic
def decline(booking, mentor):
    b = _get(booking.pk)
    if b.mentor_id != mentor.id or b.status not in ("requested", "accepted"):
        raise MentorError(_("Not allowed."))
    _refund(b, mentor, status="declined", kind="mentor_declined")


@transaction.atomic
def cancel(booking, mentee):
    b = _get(booking.pk)
    if b.mentee_id != mentee.id or b.status not in ("requested", "accepted"):
        raise MentorError(_("Not allowed."))
    if b.status == "accepted" and b.when - timezone.now() < timedelta(hours=FREE_CANCEL_HOURS):
        raise MentorError(_("Confirmed sessions can only be cancelled more than %(h)s hours before the start.") % {"h": FREE_CANCEL_HOURS})
    _refund(b, mentee, status="cancelled", kind="mentor_cancelled")


@transaction.atomic
def complete(booking, mentee):
    b = _get(booking.pk)
    if b.mentee_id != mentee.id or b.status != "accepted":
        raise MentorError(_("Not allowed."))
    if b.when > timezone.now():
        raise MentorError(_("You can confirm the session after its start time."))
    _release(b, mentee)


@transaction.atomic
def dispute(booking, user, reason):
    b = _get(booking.pk)
    if user.id not in (b.mentee_id, b.mentor_id) or b.status != "accepted":
        raise MentorError(_("Not allowed."))
    if not (reason or "").strip():
        raise MentorError(_("Please explain the problem."))
    b.status, b.note = "disputed", reason.strip()[:500]
    b.save(update_fields=["status", "note"])
    other = b.mentor if user.id == b.mentee_id else b.mentee
    notify(other, user, "mentor_disputed", link=_link(b), note=b.topic[:60])


@transaction.atomic
def resolve_dispute(booking, staff_user, pay_mentor):
    b = _get(booking.pk)
    if b.status != "disputed":
        raise MentorError(_("Not in dispute."))
    _release(b, staff_user) if pay_mentor else _refund(b, staff_user)


@transaction.atomic
def rate(booking, mentee, rating, text=""):
    b = _get(booking.pk)
    if b.mentee_id != mentee.id or b.status != "completed" or b.rating:
        raise MentorError(_("Not allowed."))
    if not 1 <= int(rating) <= 5:
        raise MentorError(_("Rating must be 1 to 5."))
    b.rating, b.review = int(rating), (text or "")[:500]
    b.save(update_fields=["rating", "review"])


def settle_overdue(now=None):
    """Confirmed sessions the mentee never confirmed are paid out AUTO_RELEASE_DAYS after the start; requests nobody answered are refunded."""
    now = now or timezone.now()
    n = 0
    for b in Booking.objects.filter(status="accepted", when__lte=now - timedelta(days=AUTO_RELEASE_DAYS)):
        with transaction.atomic():
            b = _get(b.pk)
            if b.status == "accepted":
                _release(b, b.mentee)
                n += 1
    for b in Booking.objects.filter(status="requested", when__lte=now):
        with transaction.atomic():
            b = _get(b.pk)
            if b.status == "requested":
                _refund(b, b.mentor, status="refunded", kind="mentor_declined")
                n += 1
    return n
