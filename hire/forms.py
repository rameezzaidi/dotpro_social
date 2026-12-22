from django import forms
from django.utils.translation import gettext_lazy as _

from core.richtext import RichFormMixin

from .models import FreelanceProfile, Gig, Proposal, TalentProfile


class GigForm(RichFormMixin, forms.ModelForm):
    rich_fields = ("description",)

    class Meta:
        model = Gig
        fields = ["title", "description", "skills", "budget", "days"]
        widgets = {"description": forms.Textarea(attrs={"rows": 8}),
                   "skills": forms.TextInput(attrs={"data-suggest": "skill", "data-multi": "", "data-all": "", "autocomplete": "off", "placeholder": "Django, REST, PostgreSQL"})}

    def clean_budget(self):
        b = self.cleaned_data["budget"]
        if b < 100 or b > 5000000:
            raise forms.ValidationError(_("Budget must be between 100 and 5,000,000."))
        return b

    def clean_days(self):
        d = self.cleaned_data["days"]
        if not 1 <= d <= 365:
            raise forms.ValidationError(_("Choose 1 to 365 days."))
        return d


class ProposalForm(RichFormMixin, forms.ModelForm):
    rich_fields = ("cover",)

    class Meta:
        model = Proposal
        fields = ["cover", "price", "days"]
        widgets = {"cover": forms.Textarea(attrs={"rows": 5})}

    def clean_price(self):
        p = self.cleaned_data["price"]
        if p < 100 or p > 5000000:
            raise forms.ValidationError(_("Price must be between 100 and 5,000,000."))
        return p


class TalentForm(forms.ModelForm):
    class Meta:
        model = TalentProfile
        fields = ["listed", "availability", "note"]


class FreelanceForm(forms.ModelForm):
    class Meta:
        model = FreelanceProfile
        fields = ["available", "headline", "rate"]
        widgets = {"headline": forms.TextInput(attrs={"placeholder": "Django developer"}), "rate": forms.NumberInput(attrs={"min": 0, "step": 100})}

    def clean_rate(self):
        r = self.cleaned_data.get("rate")
        if r is not None and r > 1000000:
            raise forms.ValidationError(_("That rate looks too high."))
        return r
