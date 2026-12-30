from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from core import tz

from .models import AdCampaign


class CampaignForm(forms.Form):
    objective = forms.ChoiceField(choices=AdCampaign.OBJECTIVES, widget=forms.RadioSelect)
    post = forms.IntegerField(required=False)
    company = forms.IntegerField(required=False)
    lead_form = forms.IntegerField(required=False)
    name = forms.CharField(label=_("Campaign name"), max_length=100)
    headline = forms.CharField(label=_("Headline"), max_length=90, required=False)
    cta = forms.ChoiceField(label=_("Button"), choices=AdCampaign.CTAS)
    countries = forms.MultipleChoiceField(label=_("Countries"), required=False, choices=[])
    skills = forms.CharField(label=_("Skills (optional)"), max_length=300, required=False)
    network_only = forms.BooleanField(label=_("Only my connections and followers"), required=False)
    budget = forms.DecimalField(label=_("Total budget"), min_value=0, decimal_places=2, max_digits=12)
    days = forms.IntegerField(label=_("Duration (days)"), min_value=1, max_value=90, initial=7)
    daily_budget = forms.DecimalField(label=_("Daily budget cap"), min_value=0, decimal_places=2, max_digits=12, required=False)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["countries"].choices = tz.countries()
        self.fields["budget"].initial = max(settings.ADS_MIN_BUDGET * 2, settings.ADS_MIN_BUDGET)
