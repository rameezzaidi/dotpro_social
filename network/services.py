from django.db.models import Q

from .models import Connection


def connections_qs(user):
    return Connection.objects.filter(status=Connection.ACCEPTED).filter(Q(sender=user) | Q(receiver=user))


def connected_ids(user):
    ids = set()
    for s, r in connections_qs(user).values_list("sender_id", "receiver_id"):
        ids.add(r if s == user.id else s)
    return ids


def find_connection(a, b):
    """a aur b ke darmiyan koi bhi direction ka Connection record (ya None)."""
    return Connection.objects.filter(Q(sender=a, receiver=b) | Q(sender=b, receiver=a)).first()


def relation(user, other):
    """('self'|'connected'|'sent'|'received'|'none', connection_or_None)"""
    if user.id == other.id:
        return "self", None
    conn = find_connection(user, other)
    if not conn:
        return "none", None
    if conn.status == Connection.ACCEPTED:
        return "connected", conn
    return ("sent" if conn.sender_id == user.id else "received"), conn


def attach_relations(user, people):
    """Har person par rel_status / rel_pk attributes laga deta hai (cards ke buttons ke liye)."""
    people = list(people)
    if not people:
        return people
    ids = [p.id for p in people]
    conns = Connection.objects.filter(
        Q(sender=user, receiver_id__in=ids) | Q(receiver=user, sender_id__in=ids)
    )
    mapping = {}
    for c in conns:
        other = c.receiver_id if c.sender_id == user.id else c.sender_id
        if c.status == Connection.ACCEPTED:
            mapping[other] = ("connected", c.pk)
        else:
            mapping[other] = ("sent" if c.sender_id == user.id else "received", c.pk)
    for p in people:
        if p.id == user.id:
            p.rel_status, p.rel_pk = "self", None
        else:
            p.rel_status, p.rel_pk = mapping.get(p.id, ("none", None))
    return people


def my_skill_keys(user):
    return {n.strip().lower() for n in user.skills.values_list("name", flat=True) if n.strip()}


def skill_matches(user, limit=6):
    """Members who share skills with `user`, best match first. Each gets `.shared_skills`.

    Skill names are compared without regard to capitals. People already connected or with a pending request are left out.
    """
    from accounts.models import Skill, User
    from moderation.services import users_for

    mine = my_skill_keys(user)
    if not mine:
        return []
    excluded = {user.id}
    for s, r in Connection.objects.filter(Q(sender=user) | Q(receiver=user)).values_list("sender_id", "receiver_id"):
        excluded.add(s)
        excluded.add(r)
    same = Q()
    for name in mine:
        same |= Q(name__iexact=name)
    allowed = users_for(User.objects.filter(is_active=True, is_staff=False), user).exclude(id__in=excluded)
    shared = {}
    for uid, name in Skill.objects.filter(same, user__in=allowed).values_list("user_id", "name"):
        shared.setdefault(uid, {})[name.strip().lower()] = name.strip()
    top = sorted(shared, key=lambda uid: (-len(shared[uid]), -uid))[:limit]
    people = User.objects.in_bulk(top)
    out = []
    for uid in top:
        person = people[uid]
        person.shared_skills = [shared[uid][k] for k in sorted(shared[uid])]
        out.append(person)
    return attach_relations(user, out)


def suggestions(user, limit=6):
    from accounts.models import User

    excluded = {user.id}
    for s, r in Connection.objects.filter(Q(sender=user) | Q(receiver=user)).values_list("sender_id", "receiver_id"):
        excluded.add(s)
        excluded.add(r)
    from moderation.services import users_for

    matched = skill_matches(user, limit)  # shared skills come first
    taken = {p.id for p in matched}
    try:  # relevance first (skills, goals, company, hiring); newest members fill the rest
        from growth.services import smart_people

        ranked = [p for p, _s, _r in smart_people(user, limit) if p.id not in taken]
    except Exception:
        ranked = []
    ranked = (matched + ranked)[:limit]
    qs = users_for(User.objects.filter(is_active=True, is_staff=False), user).exclude(id__in=excluded | {p.id for p in ranked}).order_by("-date_joined")[: max(0, limit - len(ranked))]
    return attach_relations(user, ranked + list(qs))
