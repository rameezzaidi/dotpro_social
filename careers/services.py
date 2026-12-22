from .models import csv_list


def user_skill_names(user):
    return {s.name.strip().lower() for s in user.skills.all()}


def match_score(user, required):
    """(percent, matched, missing) — user ki skills vs required skills (case-insensitive)."""
    req = csv_list(required) if isinstance(required, str) else list(required)
    if not req:
        return None, [], []
    have = user_skill_names(user)
    matched = [r for r in req if r.lower() in have]
    missing = [r for r in req if r.lower() not in have]
    return round(len(matched) * 100 / len(req)), matched, missing
