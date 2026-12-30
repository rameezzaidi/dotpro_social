from django import template

register = template.Library()


@register.simple_tag
def profile_lead_url(profile):
    from ..models import LeadForm

    f = LeadForm.objects.filter(owner=profile, show_on_profile=True, is_active=True).only("slug").first()
    return f.get_absolute_url() if f else ""
