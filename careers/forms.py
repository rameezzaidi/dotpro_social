from django import forms

from core.richtext import RichFormMixin
from django.utils.translation import gettext_lazy as _

from .models import JobAlert, Application, Company, Job, Service, ServiceRequest


class CompanyForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('about',)

    class Meta:
        model = Company
        fields = ["name", "category", "tagline", "industry", "size", "stage", "website", "location", "about", "logo"]
        widgets = {"about": forms.Textarea(attrs={"rows": 5}), "location": forms.TextInput(attrs={"data-suggest": "city", "autocomplete": "off", "placeholder": "City, Country"})}


class JobForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('description',)

    class Meta:
        model = Job
        fields = ["title", "company", "kind", "workplace", "location", "description", "skills",
                  "budget_min", "budget_max", "currency", "deadline", "is_open"]
        widgets = {"description": forms.Textarea(attrs={"rows": 7}), "deadline": forms.DateInput(attrs={"type": "date"}),
                   "skills": forms.TextInput(attrs={"placeholder": "Python, Django, SQL", "data-suggest": "skill", "data-multi": "", "data-all": "", "autocomplete": "off"}),
                   "location": forms.TextInput(attrs={"data-suggest": "city", "autocomplete": "off", "placeholder": "City, Country"})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company"].queryset = Company.objects.filter(owner=user) if user else Company.objects.none()
        self.fields["company"].required = False
        self.fields["company"].label = _("Post as company (optional)")

    def clean(self):
        d = super().clean()
        if d.get("budget_min") and d.get("budget_max") and d["budget_max"] < d["budget_min"]:
            raise forms.ValidationError(_("Maximum budget cannot be lower than the minimum."))
        return d


class ApplicationForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('cover_letter',)

    class Meta:
        model = Application
        fields = ["cover_letter", "proposed_rate", "with_cv"]
        widgets = {"cover_letter": forms.Textarea(attrs={"rows": 6, "placeholder": _("Why are you a great fit?")})}


class ServiceForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('description',)

    class Meta:
        model = Service
        fields = ["title", "category", "description", "skills", "price_from", "currency", "delivery_days", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 6})}


class ServiceRequestForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('message',)

    class Meta:
        model = ServiceRequest
        fields = ["message", "budget"]
        widgets = {"message": forms.Textarea(attrs={"rows": 5})}


class JobAlertForm(forms.ModelForm):
    class Meta:
        model = JobAlert
        fields = ["keywords", "location", "kind", "workplace"]
