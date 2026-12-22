from django import forms

from core.richtext import RichFormMixin
from django.utils.translation import gettext_lazy as _

from .models import Group, PageMessage


class GroupForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('description', 'rules')

    class Meta:
        model = Group
        fields = ["name", "description", "privacy", "rules", "cover"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "rules": forms.Textarea(attrs={"rows": 3}),
            "privacy": forms.RadioSelect,
        }


class MessageForm(forms.ModelForm):
    class Meta:
        model = PageMessage
        fields = ["body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 2, "placeholder": _("Write a message..."), "maxlength": 2000})}

    def clean_body(self):
        b = (self.cleaned_data["body"] or "").strip()
        if not b:
            raise forms.ValidationError(_("Message cannot be empty."))
        return b


class AddAdminForm(forms.Form):
    email = forms.EmailField(label=_("Email of the person to add"))
