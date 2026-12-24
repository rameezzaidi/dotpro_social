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


def draft_cover_letter(user, job):
    """A first draft made from the member's profile and the job (no AI needed). They edit it before sending."""
    from django.utils.translation import gettext as _

    _pct, matched, _missing = match_score(user, job.skills)
    exp = user.experiences.first()
    skills = ", ".join(matched or [s.name for s in user.skills.all()[:5]])
    who = user.full_name
    place = job.company.name if job.company_id else job.poster.full_name
    lines = [_("Dear Hiring Team at %(c)s,") % {"c": place}, ""]
    lines.append(_("I am writing to apply for the %(t)s position.") % {"t": job.title})
    if exp:
        lines.append(_("I currently work as %(r)s at %(co)s.") % {"r": exp.title, "co": exp.company} if exp.is_current else _("Most recently I worked as %(r)s at %(co)s.") % {"r": exp.title, "co": exp.company})
    if skills:
        lines.append(_("My experience with %(s)s matches what you are looking for.") % {"s": skills})
    lines.append(_("I would welcome the chance to discuss how I can contribute to your team."))
    lines += ["", _("Kind regards,"), who]
    return "\n".join(lines)
