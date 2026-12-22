from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Booking, MentorProfile


class MentorForm(forms.ModelForm):
    class Meta:
        model = MentorProfile
        fields = ["active", "headline", "topics", "price", "about"]
        widgets = {"about": forms.Textarea(attrs={"rows": 4})}

    def clean_price(self):
        p = self.cleaned_data["price"]
        if not 200 <= p <= 100000:
            raise forms.ValidationError(_("Price must be between PKR 200 and 100,000."))
        return p


class BookingForm(forms.ModelForm):
    when = forms.DateTimeField(label=_("Preferred time"), widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"), input_formats=["%Y-%m-%dT%H:%M"])

    class Meta:
        model = Booking
        fields = ["topic", "when", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}
