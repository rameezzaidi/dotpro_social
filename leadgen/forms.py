from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Lead, LeadForm


class LeadFormForm(forms.ModelForm):
    class Meta:
        model = LeadForm
        fields = ["title", "intro", "ask_phone", "ask_company", "ask_message", "question", "thank_you", "show_on_profile", "is_active"]
        labels = {"title": _("Form title"), "intro": _("Introduction"), "ask_phone": _("Ask for phone number"), "ask_company": _("Ask for company name"),
                  "ask_message": _("Ask for a message"), "question": _("Extra question (optional)"), "thank_you": _("Thank-you message"),
                  "show_on_profile": _("Show a “Get in touch” button on my profile"), "is_active": _("Accepting leads")}
        widgets = {"title": forms.TextInput(attrs={"placeholder": _("e.g. Get a free quote")}), "intro": forms.Textarea(attrs={"rows": 4}),
                   "question": forms.TextInput(attrs={"placeholder": _("e.g. What is your budget?")})}


class PublicLeadForm(forms.Form):
    name = forms.CharField(label=_("Your name"), max_length=100)
    email = forms.EmailField(label=_("Email"))
    phone = forms.CharField(label=_("Phone / WhatsApp"), max_length=30, required=False)
    company = forms.CharField(label=_("Company"), max_length=100, required=False)
    message = forms.CharField(label=_("Message"), max_length=1500, required=False, widget=forms.Textarea(attrs={"rows": 4}))
    answer = forms.CharField(max_length=300, required=False)
    site_url = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))   # honeypot

    def __init__(self, lead_form, *a, **kw):
        super().__init__(*a, **kw)
        f = lead_form
        if not f.ask_phone:
            del self.fields["phone"]
        if not f.ask_company:
            del self.fields["company"]
        if not f.ask_message:
            del self.fields["message"]
        if f.question:
            self.fields["answer"].label = f.question
        else:
            del self.fields["answer"]

    def clean_phone(self):
        raw = self.cleaned_data.get("phone", "").strip()
        digits = "".join(c for c in raw if c.isdigit())
        if raw and not 7 <= len(digits) <= 15:
            raise forms.ValidationError(_("Enter a valid phone number."))
        return raw
