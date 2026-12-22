"""Company naam normalize karna (ABC, abc, "ABC Pvt. Ltd." sab ek hi company) + colleagues ko notify karna."""
import re

from django.utils.text import slugify

SUFFIXES = {"pvt", "private", "ltd", "limited", "llc", "inc", "co", "corp", "corporation", "company", "smc", "plc", "llp", "pte"}

# title ke keywords se org level (0 = sab se upar)
LEVELS = [
    (0, "Leadership", ("ceo", "cto", "cfo", "coo", "cmo", "chief", "founder", "owner", "president", "managing director", "chairman", "partner")),
    (1, "Management", ("director", "head", "manager", "vp", "vice president", "superintendent", "supervisor")),
    (2, "Senior & Leads", ("lead", "senior", "sr.", "sr ", "principal", "architect", "specialist")),
]
LEVEL_NAMES = {0: "Leadership", 1: "Management", 2: "Senior & Leads", 3: "Team"}


def company_key(name):
    s = re.sub(r"\(.*?\)", " ", (name or "").lower())
    words = [w for w in re.split(r"[^\w]+", s) if w and w not in SUFFIXES]
    return slugify(" ".join(words))[:140] or slugify(name or "")[:140]


def level_of(title):
    t = (title or "").lower()
    for lvl, _name, words in LEVELS:
        if any(re.search(r"\b" + re.escape(w.strip()) , t) for w in words):
            return lvl
    return 3


def notify_colleagues(user, experience):
    """Is company ke baaqi sab employees (current + past) ko notification, bulk me."""
    from accounts.models import Experience
    from notifications.models import Notification
    from django.urls import reverse

    key = experience.company_key
    if not key:
        return 0
    link = reverse("accounts:company_tree", args=[key])
    kind = "colleague_joined" if experience.is_current else "colleague_past"
    ids = set(Experience.objects.filter(company_key=key, user__is_active=True).exclude(user=user).values_list("user_id", flat=True))
    already = set(Notification.objects.filter(actor=user, link=link, kind__in=("colleague_joined", "colleague_past")).values_list("recipient_id", flat=True))
    rows = [Notification(recipient_id=i, actor=user, kind=kind, link=link, note=experience.company[:140]) for i in list(ids - already)[:1000]]
    Notification.objects.bulk_create(rows)
    return len(rows)
