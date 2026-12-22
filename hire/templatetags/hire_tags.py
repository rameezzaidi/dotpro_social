from django import template

from hire import matching
from hire.models import Gig

register = template.Library()


@register.inclusion_tag("hire/_home_card.html", takes_context=True)
def hire_home_card(context):
    u = context["request"].user
    fl = getattr(u, "freelance", None)
    jobs = [(g, pct) for g, pct, _h in matching.matching_gigs(u, 3)] if fl and fl.available else []
    people = [(f, pct, g) for f, pct, _h, g in matching.suggestions_for_finder(u, per_gig=2, limit=3)]
    return {"jobs": jobs, "people": people, "show": bool(jobs or people)}


@register.inclusion_tag("hire/_invite_menu.html", takes_context=True)
def invite_menu(context, profile):
    u = context["request"].user
    fl = getattr(profile, "freelance", None)
    if not fl or not fl.available or profile.id == u.id:
        return {"gigs": []}
    invited = set(fl.user.gig_invites.values_list("gig_id", flat=True))
    gigs = [g for g in Gig.objects.filter(client=u, status="open")[:8] if g.pk not in invited and not g.proposals.filter(freelancer=profile).exists()]
    return {"gigs": gigs, "profile": profile, "request": context["request"]}
