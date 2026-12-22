"""Reputation, client feedback and colleague verification.

Reputation (0-100) is computed ONLY from things that cannot be bought:
  identity + profile 15 | live-verified skills 20 | colleague-verified experience 25 | completed work 15 | client feedback 25
minus conduct strikes. No payment, tip, wallet, boost or subscription input exists anywhere in this module."""
from core.richtext import sanitize, to_text
from datetime import date, timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from notifications.services import notify

from .models import ExperienceConfirmation, Review

WEIGHTS = {"identity": 15, "skills": 20, "experience": 25, "work": 15, "feedback": 25}


# =================================================================== colleague verification
def _span(exp):
    return exp.start_date, exp.end_date or date.today()


def overlap_days(a, b):
    s1, e1 = _span(a)
    s2, e2 = _span(b)
    return (min(e1, e2) - max(s1, s2)).days


def eligible_colleagues(exp):
    """People who really worked at the same company at the same time (overlap >= TRUST_MIN_OVERLAP_DAYS)."""
    from accounts.models import Experience
    from moderation.services import users_for

    if not exp.company_key:
        return []
    out, seen = [], set()
    others = Experience.objects.filter(company_key=exp.company_key, user__is_active=True).exclude(user=exp.user).select_related("user")
    ok_users = set(users_for(exp.user.__class__.objects.filter(id__in=[o.user_id for o in others]), exp.user).values_list("id", flat=True))
    for o in others:
        if o.user_id in seen or o.user_id not in ok_users:
            continue
        if overlap_days(exp, o) >= settings.TRUST_MIN_OVERLAP_DAYS:
            seen.add(o.user_id)
            out.append(o.user)
    return out


def can_confirm(colleague, exp):
    return colleague.id != exp.user_id and colleague.id in {u.id for u in eligible_colleagues(exp)}


def request_confirmation(exp, colleagues, project_title=""):
    """Creates pending requests (employment, plus project contribution if a title is given). -> number created."""
    allowed = {u.id: u for u in eligible_colleagues(exp)}
    made = 0
    for c in colleagues:
        if c.id not in allowed:
            continue
        kinds = [("employment", "")] + ([("project", project_title[:140])] if project_title.strip() else [])
        created_any = False
        for kind, title in kinds:
            _o, created = ExperienceConfirmation.objects.get_or_create(experience=exp, colleague=c, kind=kind, project_title=title)
            if created:
                made += 1
                created_any = True
            elif _o.status == "declined":
                pass
        if created_any:
            notify(c, exp.user, "verify_request", link="/trust/requests/", note=exp.company[:60])
    return made


def decide(conf, colleague, confirm, note=""):
    if conf.colleague_id != colleague.id:
        return False
    if confirm and not can_confirm(colleague, conf.experience):
        return False
    conf.status = "confirmed" if confirm else "declined"
    conf.note = note[:300]
    conf.decided = timezone.now()
    conf.save()
    if confirm:
        notify(conf.experience.user, colleague, "verify_done", link=conf.experience.user.get_absolute_url(), note=conf.experience.company[:60])
    return True


def experience_status(exp):
    """-> dict(count, verified, projects[(title, colleague)])  count = distinct colleagues who confirmed employment."""
    rows = [c for c in exp.confirmations.select_related("colleague") if c.status == "confirmed" and c.colleague.restriction == ""]
    emp = {c.colleague_id for c in rows if c.kind == "employment"}
    return {
        "count": len(emp), "verified": len(emp) >= settings.TRUST_MIN_CONFIRMATIONS,
        "projects": [(c.project_title, c.colleague) for c in rows if c.kind == "project"],
    }


def annotate_experiences(experiences):
    exps = list(experiences)
    for e in exps:
        e.trust = experience_status(e)
    return exps


# =================================================================== client feedback
def _reviewable_services(user):
    from careers.models import ServiceRequest

    for r in ServiceRequest.objects.filter(client=user, status="completed").select_related("service__provider"):
        yield ("service", r.id, r.service.provider, r.service.title)


def _reviewable_hires(user):
    from careers.models import Application

    for a in Application.objects.filter(job__poster=user, status="hired").select_related("applicant", "job"):
        yield ("job", a.id, a.applicant, a.job.title)


def _reviewable_collabs(user):
    from collab.models import CollabProject, Member

    for p in CollabProject.objects.filter(stage="launched", memberships__user=user).distinct():
        for m in Member.objects.filter(project=p).exclude(user=user).select_related("user"):
            yield ("collab", p.id, m.user, p.title)
        if p.owner_id != user.id:
            yield ("collab", p.id, p.owner, p.title)


def _reviewable_gigs(user):
    from hire.models import Contract

    for c in Contract.objects.filter(status="completed").filter(Q(client=user) | Q(freelancer=user)).select_related("gig", "client", "freelancer"):
        yield ("gig", c.id, c.other(user), c.gig.title)


def pending_feedback(user):
    """Engagements I took part in and have not rated yet: [(kind, ref_id, person, context)]."""
    done = set(Review.objects.filter(reviewer=user).values_list("kind", "ref_id", "subject_id"))
    out, seen = [], set()
    for gen in (_reviewable_services, _reviewable_hires, _reviewable_collabs, _reviewable_gigs):
        for kind, ref, person, ctx in gen(user):
            key = (kind, ref, person.id)
            if key in done or key in seen:
                continue
            seen.add(key)
            out.append((kind, ref, person, ctx))
    return out


def find_engagement(user, kind, ref_id, subject_id):
    for k, ref, person, ctx in pending_feedback(user):
        if (k, ref, person.id) == (kind, ref_id, subject_id):
            return person, ctx
    return None, ""


def _clean_review_text(text):
    clean = sanitize((text or "")[:6000])
    return clean if len(to_text(clean)) <= 1000 else sanitize(to_text(clean)[:1000])


def leave_review(reviewer, kind, ref_id, subject, rating, text=""):
    person, ctx = find_engagement(reviewer, kind, ref_id, subject.id)
    if not person:
        return None, _("You can only give feedback after working together.")
    if not 1 <= rating <= 5:
        return None, _("Choose 1 to 5 stars.")
    if reviewer.restriction:
        return None, _("Your account is restricted right now.")
    r = Review.objects.create(reviewer=reviewer, subject=subject, kind=kind, ref_id=ref_id, context=ctx[:160], rating=rating, text=_clean_review_text(text))
    notify(subject, reviewer, "review_new", link=subject.get_absolute_url() + "#feedback", note="%d/5" % rating)
    return r, None


def review_weight(reviewer):
    """Reviews from identity-verified accounts count fully, others a bit less. Never depends on money."""
    return 1.0 if reviewer.is_verified else 0.7


def visible_reviews(user):
    return Review.objects.filter(subject=user, hidden=False, reviewer__restriction="").select_related("reviewer")


# =================================================================== reputation
def _identity(user):
    from proof.services import strength

    pts = 8 if user.is_verified else 0
    pts += round(strength(user)[0] * 0.07)  # up to 7
    return min(WEIGHTS["identity"], pts), (_("Identity verified") if user.is_verified else _("Identity not verified yet"))


def _skills(user):
    from proof.services import badges

    b = badges(user)
    tests = sum(1 for x in b if x["kind"] == "test")
    ch = sum(1 for x in b if x["kind"] == "challenge")
    pts = min(4, tests) * 5 + min(5, ch) * 4
    return min(WEIGHTS["skills"], pts), _("%(t)s live-verified skills, %(c)s approved challenges") % {"t": tests, "c": ch}


def _experience(user):
    pts, verified, partial = 0, 0, 0
    for e in user.experiences.all():
        st = experience_status(e)
        if st["verified"]:
            verified += 1
            pts += 10 if verified == 1 else 5
            pts += min(3, len(st["projects"])) * 1
        elif st["count"]:
            partial += 1
            pts += 4
    return min(WEIGHTS["experience"], pts), _("%(v)s verified, %(p)s partly confirmed jobs") % {"v": verified, "p": partial}


def _work(user):
    from careers.models import ServiceRequest
    from collab.models import Member

    projects = min(3, user.projects.exclude(url="").count()) * 2
    services = ServiceRequest.objects.filter(service__provider=user, status="completed").count()
    launched = Member.objects.filter(user=user, project__stage="launched").count()
    pts = projects + min(6, services * 3) + min(6, launched * 3)
    return min(WEIGHTS["work"], pts), _("%(p)s portfolio projects, %(s)s completed client jobs, %(l)s launched team projects") % {"p": user.projects.count(), "s": services, "l": launched}


def feedback_summary(user):
    rows = list(visible_reviews(user))
    wsum = sum(review_weight(r.reviewer) for r in rows)
    if not rows:
        return {"n": 0, "avg": 0, "bayes": 0, "confidence": 0}
    avg = sum(review_weight(r.reviewer) * r.rating for r in rows) / wsum
    bayes = (avg * wsum + 3.0 * 2) / (wsum + 2)      # a few reviews cannot push the score to the top
    return {"n": len(rows), "avg": round(avg, 1), "bayes": bayes, "confidence": min(1.0, wsum / 5)}


def _feedback(user):
    f = feedback_summary(user)
    pts = WEIGHTS["feedback"] * ((f["bayes"] - 1) / 4) * f["confidence"] if f["n"] else 0
    return round(min(WEIGHTS["feedback"], pts)), (_("%(a)s average from %(n)s reviews") % {"a": f["avg"], "n": f["n"]} if f["n"] else _("No feedback yet"))


def _conduct(user):
    from moderation.models import Sanction

    since = timezone.now() - timedelta(days=180)
    strikes = Sanction.objects.filter(user=user, starts__gte=since).exclude(status="lifted").count()
    return -min(25, strikes * 5), strikes


def label(score):
    return (_("Highly trusted") if score >= 80 else _("Trusted") if score >= 60 else _("Established") if score >= 40 else _("Emerging") if score >= 20 else _("New"))


def reputation(user):
    """-> dict(score, label, parts=[(key, title, points, max, detail)], penalty)"""
    parts = []
    for key, title, fn in (("identity", _("Identity & profile"), _identity), ("skills", _("Live-verified skills"), _skills),
                           ("experience", _("Verified experience"), _experience), ("work", _("Completed work"), _work),
                           ("feedback", _("Client feedback"), _feedback)):
        pts, detail = fn(user)
        parts.append((key, title, pts, WEIGHTS[key], detail))
    pen, strikes = _conduct(user)
    score = max(0, min(100, sum(p[2] for p in parts) + pen))
    return {"score": score, "label": label(score), "parts": parts, "penalty": -pen, "strikes": strikes}


# =================================================================== Skill Passport
def passport_data(user, show_gigs=True):
    """Everything on the passport is a verified fact; nothing is typed in by the owner."""
    from decimal import Decimal

    from proof.services import badges

    exps = []
    for e in user.experiences.all():
        st = experience_status(e)
        exps.append({"title": e.title, "company": e.company, "start": e.start_date, "end": e.end_date, "current": e.is_current, "count": st["count"], "verified": st["verified"], "projects": st["projects"]})
    fb = feedback_summary(user)
    gigs_done, gig_reviews = 0, 0
    if show_gigs:
        from hire.models import Contract

        gigs_done = Contract.objects.filter(freelancer=user, status="completed").count()
    return {
        "rep": reputation(user), "badges": badges(user), "experiences": exps,
        "verified_jobs": sum(1 for x in exps if x["verified"]), "feedback": fb,
        "reviews": list(visible_reviews(user)[:6]), "gigs_done": gigs_done, "show_gigs": show_gigs,
        "projects": user.projects.all()[:6], "certs": user.certifications.all()[:6] if hasattr(user, "certifications") else [],
        "skills": [s.name for s in user.skills.all()],
    }
