"""Birthdays and wishes. Only day and month are kept, and only connections can see them.

Every read is guarded: until the two new tables exist in the live database the pages keep working without birthdays.
"""
import calendar
import datetime as dt
from functools import wraps
from zoneinfo import ZoneInfo

from django.db import DatabaseError, transaction
from django.utils import timezone

from .models import Birthday, BirthdayWish
from .services import connected_ids


def guarded(default):
    def wrap(fn):
        @wraps(fn)
        def inner(*args, **kwargs):
            try:
                with transaction.atomic():
                    return fn(*args, **kwargs)
            except DatabaseError:
                return default() if callable(default) else default
        return inner
    return wrap


def local_today(user):
    """Today's date where that member lives, so a birthday starts at their own midnight."""
    try:
        return timezone.localdate(timezone=ZoneInfo(user.timezone))
    except Exception:
        return timezone.localdate()


def date_in(year, month, day):
    """29 February is celebrated on 28 February in other years."""
    if month == 2 and day == 29 and not calendar.isleap(year):
        day = 28
    return dt.date(year, month, day)


def next_date(b, today):
    found = date_in(today.year, b.month, b.day)
    return found if found >= today else date_in(today.year + 1, b.month, b.day)


@guarded(None)
def birthday_of(user):
    return Birthday.objects.filter(user=user).first()


@guarded(list)
def upcoming(user, days=30):
    """Connections whose birthday is today or within `days` days, soonest first."""
    from moderation.services import users_for

    from accounts.models import User

    people = users_for(User.objects.filter(is_active=True, id__in=connected_ids(user)), user)
    rows = Birthday.objects.filter(user__in=people, visibility="connections").select_related("user")
    wished = set(BirthdayWish.objects.filter(sender=user, year__gte=timezone.localdate().year - 1).values_list("recipient_id", "year"))
    out = []
    for b in rows:
        today = local_today(b.user)
        when = next_date(b, today)
        away = (when - today).days
        if away <= days:
            b.date, b.days_away, b.is_today = when, away, away == 0
            b.wished = (b.user_id, when.year) in wished
            out.append(b)
    return sorted(out, key=lambda b: (b.days_away, b.user.first_name.lower()))


def todays(user):
    return upcoming(user, days=0)


@guarded(False)
def is_birthday(user):
    b = Birthday.objects.filter(user=user).first()
    today = local_today(user)
    return bool(b) and date_in(today.year, b.month, b.day) == today


@guarded(None)
def wish_target(sender, other):
    """The other member's Birthday row if `sender` may send a wish today, else None."""
    from moderation.services import is_blocked_between

    if other.id == sender.id or other.id not in connected_ids(sender) or is_blocked_between(sender, other):
        return None
    b = Birthday.objects.filter(user=other, visibility="connections").first()
    today = local_today(other)
    if not b or date_in(today.year, b.month, b.day) != today:
        return None
    return b


@guarded(list)
def my_wishes(user):
    from moderation.models import UserBlock

    blocked = UserBlock.objects.filter(blocker=user).values("blocked_id")
    return list(BirthdayWish.objects.filter(recipient=user, year=local_today(user).year)
                .exclude(sender_id__in=blocked).select_related("sender")[:100])
