from django import forms

from core.richtext import RichFormMixin
from django.utils.translation import gettext_lazy as _

from .models import JobAlert, Application, Company, Interview, Job, JobQuestion, Service, ServiceRequest, csv_list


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
                  "budget_min", "budget_max", "currency", "deadline", "is_open", "ask_phone", "ask_experience", "ask_notice"]
        widgets = {"description": forms.Textarea(attrs={"rows": 7}), "deadline": forms.DateInput(attrs={"type": "date"}),
                   "skills": forms.TextInput(attrs={"placeholder": "Python, Django, SQL", "data-suggest": "skill", "data-multi": "", "data-all": "", "autocomplete": "off"}),
                   "location": forms.TextInput(attrs={"data-suggest": "city", "autocomplete": "off", "placeholder": "City, Country"})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company"].queryset = Company.objects.filter(owner=user) if user else Company.objects.none()
        self.fields["company"].required = False
        self.fields["company"].label = _("Post as company (optional)")
        if not self.instance.pk:
            self.initial.setdefault("ask_phone", True)

    def clean(self):
        d = super().clean()
        if d.get("budget_min") and d.get("budget_max") and d["budget_max"] < d["budget_min"]:
            raise forms.ValidationError(_("Maximum budget cannot be lower than the minimum."))
        return d


class ApplicationForm(RichFormMixin, forms.ModelForm):
    """The application form of ONE job: contact details the recruiter asked for, the job's own screening questions, cover letter."""
    rich_fields = ('cover_letter',)

    class Meta:
        model = Application
        fields = ["phone", "experience_years", "notice", "proposed_rate", "cover_letter", "with_cv"]
        widgets = {"cover_letter": forms.Textarea(attrs={"rows": 6, "placeholder": _("Why are you a great fit?")}),
                   "phone": forms.TextInput(attrs={"placeholder": "+92 300 1234567", "autocomplete": "tel"}),
                   "notice": forms.TextInput(attrs={"placeholder": _("e.g. Immediately, 2 weeks, 1 month")})}

    def __init__(self, *args, job=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.job = job
        self.qs = list(job.questions.all()) if job else []
        if job:
            for flag, name in ((job.ask_phone, "phone"), (job.ask_experience, "experience_years"), (job.ask_notice, "notice")):
                if not flag:
                    del self.fields[name]
                else:
                    self.fields[name].required = True
        if "phone" in self.fields:
            self.fields["phone"].help_text = _("Only the recruiter sees this.")
        # screening questions come before the cover letter
        order = [n for n in self.fields if not n.startswith("q_")]
        for q in self.qs:
            name = f"q_{q.pk}"
            if q.kind == "yesno":
                f = forms.ChoiceField(label=q.text, choices=[("", "---------"), ("yes", _("Yes")), ("no", _("No"))], required=q.required)
            elif q.kind == "choice":
                f = forms.ChoiceField(label=q.text, choices=[("", "---------")] + [(c, c) for c in q.choice_list], required=q.required)
            elif q.kind == "number":
                f = forms.IntegerField(label=q.text, required=q.required, min_value=0, max_value=10**9)
            else:
                f = forms.CharField(label=q.text, max_length=500, required=q.required)
            self.fields[name] = f
        pos = [n for n in order if n in ("phone", "experience_years", "notice", "proposed_rate")]
        rest = [n for n in order if n not in pos]
        self.order_fields(pos + [f"q_{q.pk}" for q in self.qs] + rest)

    def question_fields(self):
        return [self[f"q_{q.pk}"] for q in self.qs]

    def answers(self):
        """[(question, text, meets)] from the cleaned data."""
        out = []
        for q in self.qs:
            v = self.cleaned_data.get(f"q_{q.pk}")
            v = "" if v is None else str(v)
            if q.kind == "yesno" and v:
                v_show = _("Yes") if v == "yes" else _("No")
            else:
                v_show = v
            meets = not (q.kind == "yesno" and q.must_be and v and v != q.must_be)
            out.append((q, v_show, meets))
        return out


class InterviewForm(forms.ModelForm):
    scheduled_at = forms.DateTimeField(label=_("Date and time"), widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                                       input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"])

    class Meta:
        model = Interview
        fields = ["scheduled_at", "duration", "mode", "where", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def clean_scheduled_at(self):
        from django.utils import timezone

        v = self.cleaned_data["scheduled_at"]
        if v < timezone.now():
            raise forms.ValidationError(_("Pick a time in the future."))
        return v

    def clean_duration(self):
        v = self.cleaned_data["duration"]
        if not 10 <= v <= 480:
            raise forms.ValidationError(_("Duration must be between 10 and 480 minutes."))
        return v

    def clean(self):
        d = super().clean()
        if d.get("mode") in ("video", "onsite") and not (d.get("where") or "").strip():
            self.add_error("where", _("Add the meeting link or the address."))
        return d


class JobQuestionForm(forms.ModelForm):
    class Meta:
        model = JobQuestion
        fields = ["text", "kind", "choices", "required", "must_be"]
        widgets = {"text": forms.TextInput(attrs={"placeholder": _("e.g. Do you have 3+ years of Django experience?")}),
                   "choices": forms.TextInput(attrs={"placeholder": _("Option A, Option B")})}

    def has_changed(self):
        if not self.instance.pk:                       # an empty spare row is skipped, whatever the checkbox defaults are
            return bool((self.data.get(self.add_prefix("text")) or "").strip())
        return super().has_changed()

    def clean(self):
        d = super().clean()
        if d.get("kind") == "choice" and not csv_list(d.get("choices", "")):
            self.add_error("choices", _("Add at least one option."))
        if d.get("kind") != "yesno":
            d["must_be"] = ""
        return d


JobQuestionFormSet = forms.inlineformset_factory(Job, JobQuestion, form=JobQuestionForm, extra=3, max_num=8, validate_max=True, can_delete=True)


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
