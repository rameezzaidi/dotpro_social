from django import forms

from core.richtext import RichFormMixin
from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.utils.translation import gettext_lazy as _

from core import tz

from .models import Education, Experience, Skill, User


class EmailLoginForm(AuthenticationForm):
    username = forms.EmailField(label=_("Email address"), widget=forms.EmailInput(attrs={"autofocus": True, "placeholder": "you@example.com"}))
    password = forms.CharField(label=_("Password"), strip=False, widget=forms.PasswordInput(attrs={"placeholder": "••••••••"}))
    error_messages = {
        "invalid_login": _("Incorrect email or password. Please try again."),
        "inactive": _("This account is inactive."),
    }

    def clean_username(self):
        return self.cleaned_data["username"].lower()


class RegisterForm(forms.ModelForm):
    password1 = forms.CharField(label=_("Password"), widget=forms.PasswordInput(attrs={"placeholder": _("At least 8 characters")}))
    password2 = forms.CharField(label=_("Confirm password"), widget=forms.PasswordInput(attrs={"placeholder": "••••••••"}))

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email"]
        labels = {"first_name": _("First name"), "last_name": _("Last name"), "email": _("Email address")}
        widgets = {
            "first_name": forms.TextInput(attrs={"placeholder": _("First name")}),
            "last_name": forms.TextInput(attrs={"placeholder": _("Last name")}),
            "email": forms.EmailInput(attrs={"placeholder": "you@example.com"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ("first_name", "last_name"):
            self.fields[f].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(_("An account with this email already exists."))
        return email

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", _("The two passwords do not match."))
        elif p1:
            temp = User(first_name=data.get("first_name", ""), last_name=data.get("last_name", ""), email=data.get("email", ""))
            try:
                password_validation.validate_password(p1, temp)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class ProfileForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('about',)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "headline", "location", "about", "website", "open_to_work", "avatar"]
        labels = {
            "first_name": _("First name"), "last_name": _("Last name"), "headline": _("Headline"), "location": _("Location"),
            "about": _("About"), "website": _("Website"), "open_to_work": _("Open to work"),
            "avatar": _("Profile photo"),
        }
        widgets = {
            "headline": forms.TextInput(attrs={"placeholder": _("e.g. Software Engineer at Acme")}),
            "location": forms.TextInput(attrs={"placeholder": _("City, Country"), "data-suggest": "city", "autocomplete": "off"}),
            "about": forms.Textarea(attrs={"rows": 6, "placeholder": _("Tell people about yourself...")}),
            "website": forms.URLInput(attrs={"placeholder": "https://"}),
            "avatar": forms.ClearableFileInput(attrs={"accept": "image/*", "data-crop": "1:1", "data-crop-w": "600"}),
        }


class PreferencesForm(forms.ModelForm):
    """Language + country + timezone (country ke hisaab se)."""

    language = forms.ChoiceField(label=_("Language"), choices=settings.LANGUAGES, widget=forms.RadioSelect)
    country = forms.ChoiceField(label=_("Country"), required=False)
    timezone = forms.ChoiceField(label=_("Time zone"))

    class Meta:
        model = User
        fields = ["language", "country", "timezone", "email_notifications", "whatsapp_alerts"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = [("", "—")] + tz.countries()
        current = self.instance.timezone
        if not self.instance.country:
            self.initial["country"] = tz.country_for_timezone(current)
        zones = tz.timezones_for(self.initial.get("country") or self.instance.country) or [current]
        self.fields["timezone"].choices = [(z, tz.tz_label(z)) for z in zones]
        # POST ke waqt: submitted country ke hisaab se choices
        if self.data.get("country"):
            zones = tz.timezones_for(self.data.get("country"))
            self.fields["timezone"].choices = [(z, tz.tz_label(z)) for z in zones]

    def clean(self):
        data = super().clean()
        country, zone = data.get("country"), data.get("timezone")
        if country and zone and zone not in tz.timezones_for(country):
            self.add_error("timezone", _("This time zone does not belong to the selected country."))
        return data


def clean_logo(value):
    """Only logos that came from our suggestion sources are accepted (no arbitrary image / tracking URLs)."""
    from .lookup import is_allowed_logo

    value = (value or "").strip()
    return value if is_allowed_logo(value) else ""


class ExperienceForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('description',)

    class Meta:
        model = Experience
        fields = ["title", "company", "location", "start_date", "end_date", "is_current", "description", "logo_url"]
        labels = {
            "title": _("Title"), "company": _("Company"), "location": _("Location"), "start_date": _("Start date"),
            "end_date": _("End date"), "description": _("Description"),
        }
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "description": forms.Textarea(attrs={"rows": 4}),
            "company": forms.TextInput(attrs={"data-suggest": "company", "autocomplete": "off"}),
            "location": forms.TextInput(attrs={"data-suggest": "city", "autocomplete": "off", "placeholder": "City, Country"}),
            "logo_url": forms.HiddenInput(),
        }

    def clean_logo_url(self):
        return clean_logo(self.cleaned_data.get("logo_url"))


class EducationForm(forms.ModelForm):
    class Meta:
        model = Education
        fields = ["school", "degree", "field_of_study", "start_year", "end_year", "logo_url"]
        labels = {
            "school": _("School / University"), "degree": _("Degree"), "field_of_study": _("Field of study"),
            "start_year": _("Start year"), "end_year": _("End year"),
        }
        widgets = {
            "start_year": forms.NumberInput(attrs={"placeholder": "2013", "min": 1950, "max": 2100}),
            "end_year": forms.NumberInput(attrs={"placeholder": "2017", "min": 1950, "max": 2100}),
            "school": forms.TextInput(attrs={"data-suggest": "school", "autocomplete": "off"}),
            "logo_url": forms.HiddenInput(),
        }

    def clean_logo_url(self):
        return clean_logo(self.cleaned_data.get("logo_url"))


class SkillForm(forms.ModelForm):
    class Meta:
        model = Skill
        fields = ["name"]
        widgets = {"name": forms.TextInput(attrs={"placeholder": _("Add a skill, e.g. Python"), "data-suggest": "skill", "autocomplete": "off", "maxlength": 60})}

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())


class PrivacyForm(forms.ModelForm):
    """Privacy & messaging: who can reach me, who can find me, receipts, auto-reply."""

    message_privacy = forms.ChoiceField(label=_("Who can message me"), choices=User.MSG_CHOICES, widget=forms.RadioSelect)
    profile_visibility = forms.ChoiceField(label=_("Who can see my profile"), choices=User.VIS_CHOICES, widget=forms.RadioSelect)

    class Meta:
        model = User
        fields = ["message_privacy", "profile_visibility", "searchable", "show_read_receipts", "private_profile_views", "auto_reply_enabled", "auto_reply_text", "whatsapp", "whatsapp_visibility"]
        widgets = {"auto_reply_text": forms.Textarea(attrs={"rows": 3, "maxlength": 300, "placeholder": _("e.g. Thanks for your message. I am away until Monday and will reply then.")})}

    whatsapp_visibility = forms.ChoiceField(label=_("Who sees my WhatsApp button"), choices=User.WA_VIS, widget=forms.RadioSelect)

    def clean_whatsapp(self):
        from growth.services import normalize_whatsapp

        raw = self.cleaned_data.get("whatsapp", "")
        num = normalize_whatsapp(raw, self.instance.country)
        if num is None:
            raise forms.ValidationError(_("Use international format, e.g. +923001234567."))
        return num

    def clean(self):
        data = super().clean()
        if data.get("auto_reply_enabled") and not (data.get("auto_reply_text") or "").strip():
            self.add_error("auto_reply_text", _("Write the message that should be sent automatically."))
        return data


class CoverUploadForm(forms.Form):
    image = forms.ImageField(label=_("Cover image"), widget=forms.ClearableFileInput(attrs={"accept": "image/*", "data-crop": "4:1", "data-crop-w": "1600"}))
    use = forms.BooleanField(label=_("Use it as my profile cover now"), required=False, initial=True)

    def clean_image(self):
        from core.utils import validate_image_size
        f = self.cleaned_data["image"]
        validate_image_size(f)
        return f
