from django.urls import reverse
from core.richtext import to_text
from django.utils.translation import gettext as _

from .models import Attempt, Submission


def badges(user):
    """Verified skill badges: passed assessments (best score) + approved challenge submissions."""
    out, seen = [], set()
    for at in Attempt.objects.filter(user=user, passed=True).select_related("assessment").order_by("-score"):
        if at.assessment_id in seen:
            continue
        seen.add(at.assessment_id)
        out.append({"kind": "test", "name": at.assessment.skill_name, "detail": f"{at.score}%", "date": at.taken})
    for sub in Submission.objects.filter(user=user, status="approved").select_related("challenge"):
        out.append({"kind": "challenge", "name": sub.challenge.skill_name, "detail": sub.challenge.title, "date": sub.created})
    return out


def verified_names(user):
    return {b["name"].lower() for b in badges(user)}


def strength(user):
    """Profile strength: (score 0-100, checklist[(done, label, url)])."""
    from network.services import connected_ids

    about_ok = len(to_text(user.about)) >= 50
    items = [
        (bool(user.avatar), _("Add a profile photo"), reverse("accounts:profile_edit")),
        (bool(user.headline), _("Write a headline"), reverse("accounts:profile_edit")),
        (about_ok, _("Write an About section (50+ characters)"), reverse("accounts:profile_edit")),
        (bool(user.location), _("Add your location"), reverse("accounts:profile_edit")),
        (user.experiences.exists(), _("Add work experience"), reverse("accounts:section_add", args=["experience"])),
        (user.educations.exists(), _("Add education"), reverse("accounts:section_add", args=["education"])),
        (user.skills.count() >= 3, _("Add at least 3 skills"), user.get_absolute_url()),
        (user.projects.exists(), _("Add a portfolio project"), reverse("proof:item_add", args=["project"])),
        (bool(badges(user)), _("Earn a verified skill badge"), reverse("proof:assessments")),
        (len(connected_ids(user)) >= 5, _("Reach 5 connections"), reverse("network:index")),
    ]
    score = sum(10 for d, _l, _u in items if d)
    return score, items
