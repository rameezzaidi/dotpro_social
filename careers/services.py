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


def notify_job_alerts(job):
    """Tell people whose saved alert matches this new job (never the poster)."""
    from notifications.services import notify

    from .models import JobAlert

    seen = set()
    for a in JobAlert.objects.filter(active=True).exclude(user_id=job.poster_id).select_related("user")[:2000]:
        if a.user_id in seen or not a.matches(job):
            continue
        seen.add(a.user_id)
        notify(a.user, job.poster, "job_alert", link=job.get_absolute_url(), note=job.title)
