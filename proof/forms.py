from django import forms
from django.utils.translation import gettext_lazy as _

from core.richtext import RichFormMixin

from . import uploads
from .models import Certification, Challenge, Project, Submission


class ProjectForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('description',)

    class Meta:
        model = Project
        fields = ["title", "role", "client", "description", "url", "skills", "completed", "cover", "featured"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 6, "data-max": 4000}),
            "completed": forms.DateInput(attrs={"type": "date"}),
            "skills": forms.TextInput(attrs={"data-suggest": "skill", "data-multi": "", "data-all": "", "autocomplete": "off", "placeholder": "Django, React, PostgreSQL"}),
        }

    def clean_cover(self):
        f = self.cleaned_data.get("cover")
        if f and hasattr(f, "content_type"):
            err = uploads.check(f)
            if err:
                raise forms.ValidationError(err)
        return f


class CertificationForm(forms.ModelForm):
    class Meta:
        model = Certification
        fields = ["name", "issuer", "issued", "expires", "credential_id", "credential_url", "file"]
        widgets = {"issued": forms.DateInput(attrs={"type": "date"}), "expires": forms.DateInput(attrs={"type": "date"}),
                   "file": forms.ClearableFileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp,.pdf"})}

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if f and hasattr(f, "content_type"):
            err = uploads.check(f, allow_pdf=True)
            if err:
                raise forms.ValidationError(err)
        return f

    def clean(self):
        d = super().clean()
        if d.get("issued") and d.get("expires") and d["expires"] < d["issued"]:
            self.add_error("expires", _("Expiry cannot be before the issue date."))
        return d


class ChallengeForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('brief',)

    class Meta:
        model = Challenge
        fields = ["title", "brief", "skill_name", "reward", "is_open"]
        widgets = {"brief": forms.Textarea(attrs={"rows": 7}), "skill_name": forms.TextInput(attrs={"data-suggest": "skill", "data-all": "", "autocomplete": "off"})}


class SubmissionForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('notes',)

    class Meta:
        model = Submission
        fields = ["link", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 4})}
