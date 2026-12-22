from django import forms
from django.utils.translation import gettext_lazy as _

from . import services
from .models import BlueJob, BlueProfile


class _PhoneMixin:
    def clean_phone(self):
        d = services.clean_phone(self.cleaned_data["phone"])
        if not services.phone_ok(d):
            raise forms.ValidationError(_("Enter a valid WhatsApp number."))
        return d


class ProfileForm(_PhoneMixin, forms.ModelForm):
    consent = forms.BooleanField(label=_("Employers may contact me on this WhatsApp number"))

    class Meta:
        model = BlueProfile
        fields = ["name", "phone", "trade", "city", "years", "expected_salary", "about", "available"]

    def clean_phone(self):
        d = super().clean_phone()
        if BlueProfile.objects.filter(phone=d).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(_("This number already has a profile."))
        return d


class JobForm(_PhoneMixin, forms.ModelForm):
    class Meta:
        model = BlueJob
        fields = ["title", "trade", "city", "salary_min", "salary_max", "phone", "details"]
