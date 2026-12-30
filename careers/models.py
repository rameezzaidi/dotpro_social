from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from core.utils import validate_image_size

CURRENCIES = [("PKR", "PKR"), ("USD", "USD"), ("AED", "AED"), ("SAR", "SAR"), ("GBP", "GBP"), ("EUR", "EUR")]


def csv_list(text):
    return [p.strip() for p in (text or "").replace("\n", ",").split(",") if p.strip()]


CATEGORIES = [
    ("business", "Business / Company"), ("brand", "Brand / Product"), ("community", "Community / Organization"),
    ("public_figure", "Public figure / Creator"), ("education", "Education"), ("nonprofit", "Non-profit"), ("other", "Other"),
]


class Company(models.Model):
    SIZES = [("1-10", "1-10"), ("11-50", "11-50"), ("51-200", "51-200"), ("201-1000", "201-1000"), ("1000+", "1000+")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="companies")
    name = models.CharField(_("Business name"), max_length=140)
    slug = models.SlugField(max_length=160, unique=True, blank=True)
    tagline = models.CharField(_("Tagline"), max_length=160, blank=True)
    industry = models.CharField(_("Industry"), max_length=100, blank=True)
    size = models.CharField(_("Company size"), max_length=10, choices=SIZES, default="1-10")
    stage = models.CharField(_("Stage"), max_length=20, choices=[("idea", _("Idea")), ("startup", _("Startup")), ("established", _("Established"))], default="startup")
    website = models.URLField(_("Website"), blank=True)
    location = models.CharField(_("Location"), max_length=120, blank=True)
    about = models.TextField(_("About"), max_length=3000, blank=True)
    logo = models.ImageField(_("Logo"), upload_to="companies/%Y/%m/", blank=True, validators=[validate_image_size])
    followers = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="followed_companies", blank=True)
    admins = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="managed_pages", blank=True)
    category = models.CharField(max_length=20, choices=CATEGORIES, default="business")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "companies"

    def can_manage(self, user):
        return bool(user.is_authenticated and (self.owner_id == user.id or self.admins.filter(pk=user.pk).exists()))

    def manager_ids(self):
        return set(self.admins.values_list("id", flat=True)) | {self.owner_id}

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or "company"
            slug, n = base, 1
            while Company.objects.filter(slug=slug).exists():
                n += 1
                slug = f"{base}-{n}"
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("careers:company", args=[self.slug])

    @property
    def initials(self):
        return "".join(w[0] for w in self.name.split()[:2]).upper() or "C"


class Job(models.Model):
    KINDS = [("full_time", _("Full-time")), ("part_time", _("Part-time")), ("contract", _("Contract")),
             ("internship", _("Internship")), ("freelance", _("Freelance project"))]
    WORKPLACES = [("onsite", _("On-site")), ("remote", _("Remote")), ("hybrid", _("Hybrid"))]
    poster = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="jobs_posted")
    company = models.ForeignKey(Company, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    title = models.CharField(_("Title"), max_length=160)
    kind = models.CharField(_("Type"), max_length=12, choices=KINDS, default="full_time")
    workplace = models.CharField(_("Workplace"), max_length=8, choices=WORKPLACES, default="onsite")
    location = models.CharField(_("Location"), max_length=120, blank=True)
    description = models.TextField(_("Description"), max_length=5000)
    skills = models.CharField(_("Skills required (comma separated)"), max_length=300, blank=True)
    budget_min = models.PositiveIntegerField(_("Budget / salary from"), null=True, blank=True)
    budget_max = models.PositiveIntegerField(_("Budget / salary to"), null=True, blank=True)
    currency = models.CharField(_("Currency"), max_length=3, choices=CURRENCIES, default="PKR")
    deadline = models.DateField(_("Apply before"), null=True, blank=True)
    is_open = models.BooleanField(_("Accepting applications"), default=True)
    ask_phone = models.BooleanField(_("Ask for phone number"), default=False)
    ask_experience = models.BooleanField(_("Ask for years of experience"), default=False)
    ask_notice = models.BooleanField(_("Ask for notice period / availability"), default=False)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("careers:job", args=[self.pk])

    @property
    def skill_list(self):
        return csv_list(self.skills)

    @property
    def accepting(self):
        return self.is_open and (not self.deadline or self.deadline >= timezone.localdate())

    @property
    def budget_text(self):
        if self.budget_min and self.budget_max:
            return f"{self.currency} {self.budget_min:,} – {self.budget_max:,}"
        if self.budget_min or self.budget_max:
            return f"{self.currency} {(self.budget_min or self.budget_max):,}"
        return ""


class Application(models.Model):
    STATUSES = [("applied", _("Applied")), ("shortlisted", _("Shortlisted")), ("interviewing", _("Interviewing")),
                ("hired", _("Hired")), ("rejected", _("Not selected"))]
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="applications")
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="applications")
    cover_letter = models.TextField(_("Cover letter / proposal"), max_length=3000, blank=True)
    proposed_rate = models.PositiveIntegerField(_("Your rate / expected pay"), null=True, blank=True)
    status = models.CharField(max_length=14, choices=STATUSES, default="applied", db_index=True)
    phone = models.CharField(_("Phone number"), max_length=30, blank=True)
    experience_years = models.PositiveSmallIntegerField(_("Years of experience"), null=True, blank=True)
    notice = models.CharField(_("Notice period / available from"), max_length=60, blank=True)
    with_cv = models.BooleanField(_("Attach my CV"), default=False)   # the recruiter may open the applicant's CV, even if it was unpublished later
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["job", "applicant"], name="uniq_application")]


class JobQuestion(models.Model):
    """A screening question the recruiter adds to the application form of one job (like LinkedIn's screening questions)."""

    KINDS = [("text", _("Short answer")), ("yesno", _("Yes / No")), ("choice", _("Choose one")), ("number", _("Number"))]
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="questions")
    text = models.CharField(_("Question"), max_length=200)
    kind = models.CharField(_("Answer type"), max_length=6, choices=KINDS, default="text")
    choices = models.CharField(_("Options (comma separated, for 'Choose one')"), max_length=300, blank=True)
    required = models.BooleanField(_("Required"), default=True)
    must_be = models.CharField(_("Must answer"), max_length=3, blank=True, choices=[("", _("Any answer")), ("yes", _("Yes")), ("no", _("No"))],
                               help_text=_("For Yes/No: applicants with another answer are marked as not meeting this requirement."))
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.text

    @property
    def choice_list(self):
        return csv_list(self.choices)


class ApplicationAnswer(models.Model):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(JobQuestion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    question_text = models.CharField(max_length=200)     # kept even if the recruiter edits the question later
    answer = models.CharField(max_length=500, blank=True)
    meets = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]


class Interview(models.Model):
    """An interview the recruiter proposes to one applicant. The applicant accepts, declines or asks for another time."""

    MODES = [("video", _("Video call")), ("phone", _("Phone call")), ("onsite", _("In person"))]
    STATUSES = [("proposed", _("Waiting for reply")), ("accepted", _("Confirmed")), ("declined", _("Declined")),
                ("reschedule", _("Asked for another time")), ("cancelled", _("Cancelled")), ("done", _("Completed"))]
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="interviews")
    scheduled_at = models.DateTimeField(_("Date and time"))
    duration = models.PositiveSmallIntegerField(_("Duration (minutes)"), default=30)
    mode = models.CharField(_("Type"), max_length=7, choices=MODES, default="video")
    where = models.CharField(_("Meeting link or address"), max_length=250, blank=True)
    note = models.CharField(_("Note for the candidate"), max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="proposed", db_index=True)
    reply = models.CharField(max_length=300, blank=True)    # the candidate's message when declining / asking for another time
    reminded = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["scheduled_at"]

    @property
    def ends_at(self):
        from datetime import timedelta

        return self.scheduled_at + timedelta(minutes=self.duration)

    @property
    def is_open(self):
        return self.status in ("proposed", "accepted", "reschedule")

    def calendar_url(self):
        from urllib.parse import urlencode

        fmt = "%Y%m%dT%H%M%SZ"
        s, e = self.scheduled_at.astimezone(__import__("datetime").timezone.utc), self.ends_at.astimezone(__import__("datetime").timezone.utc)
        q = {"action": "TEMPLATE", "text": "Interview: %s" % self.application.job.title, "dates": "%s/%s" % (s.strftime(fmt), e.strftime(fmt)),
             "details": (self.note + "\n" + self.where).strip(), "location": self.where if self.mode == "onsite" else ""}
        return "https://calendar.google.com/calendar/render?" + urlencode(q)


class Shortlist(models.Model):
    """A recruiter's private list of candidates they liked (from recommended CVs or applicants), with a note."""

    recruiter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shortlisted")
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shortlisted_by")
    job = models.ForeignKey(Job, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [models.UniqueConstraint(fields=["recruiter", "candidate"], name="uniq_shortlist")]


class SavedJob(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_jobs")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="saved_by")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "job"], name="uniq_saved_job")]


class Service(models.Model):
    """Freelancer / professional ki offered service (clients yahan se hire karte hain)."""

    provider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="services")
    title = models.CharField(_("Service title"), max_length=160)
    category = models.CharField(_("Category"), max_length=80, blank=True)
    description = models.TextField(_("Description"), max_length=3000)
    skills = models.CharField(_("Skills (comma separated)"), max_length=300, blank=True)
    price_from = models.PositiveIntegerField(_("Starting price"))
    currency = models.CharField(_("Currency"), max_length=3, choices=CURRENCIES, default="PKR")
    delivery_days = models.PositiveSmallIntegerField(_("Delivery time (days)"), default=7)
    is_active = models.BooleanField(_("Visible to clients"), default=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("careers:service", args=[self.pk])

    @property
    def skill_list(self):
        return csv_list(self.skills)


class ServiceRequest(models.Model):
    STATUSES = [("new", _("New")), ("accepted", _("Accepted")), ("declined", _("Declined")), ("completed", _("Completed"))]
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="requests")
    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="service_requests")
    message = models.TextField(_("Describe what you need"), max_length=2000)
    budget = models.PositiveIntegerField(_("Your budget"), null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="new", db_index=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]


class JobAlert(models.Model):
    """Saved search: the person is notified when a new job matches."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="job_alerts")
    keywords = models.CharField(_("Keywords (title or skill)"), max_length=120, blank=True)
    location = models.CharField(_("Location"), max_length=120, blank=True)
    kind = models.CharField(_("Type"), max_length=12, choices=Job.KINDS, blank=True)
    workplace = models.CharField(_("Workplace"), max_length=8, choices=Job.WORKPLACES, blank=True)
    active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def matches(self, job):
        if self.kind and job.kind != self.kind:
            return False
        if self.workplace and job.workplace != self.workplace:
            return False
        if self.location and self.location.lower() not in (job.location or "").lower() and job.workplace != "remote":
            return False
        words = [w.lower() for w in self.keywords.replace(",", " ").split() if w.strip()]
        if words:
            hay = f"{job.title} {job.skills} {job.description}".lower()
            if not any(w in hay for w in words):
                return False
        return True

    def __str__(self):
        bits = [self.keywords, self.location, self.get_kind_display() if self.kind else "", self.get_workplace_display() if self.workplace else ""]
        return " · ".join(b for b in bits if b) or "Any job"
