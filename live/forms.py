from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from community.models import Group

from .models import LiveSession

DT_FORMATS = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"]


class LiveForm(forms.ModelForm):
    group = forms.ModelChoiceField(label=_("Share with a group (optional)"), queryset=Group.objects.none(), required=False, empty_label=_("No group"))
    scheduled_at = forms.DateTimeField(
        label=_("Schedule for (leave empty to go live now)"), required=False, input_formats=DT_FORMATS,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )

    class Meta:
        model = LiveSession
        fields = ["title", "description", "kind", "audience", "group", "scheduled_at"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user=None, **kw):
        super().__init__(*args, **kw)
        self.user = user
        self.fields["group"].queryset = Group.objects.filter(members__user=user, members__status="active", members__role="admin")
        self.fields["audience"].help_text = _("A group session is only for the members of that group.")

    def clean_scheduled_at(self):
        when = self.cleaned_data.get("scheduled_at")
        if when and when < timezone.now() - timezone.timedelta(minutes=1):
            raise forms.ValidationError(_("Choose a time in the future."))
        return when

    def clean(self):
        data = super().clean()
        if data.get("group"):
            data["audience"] = "public"  # ignored for groups, members only
        return data
