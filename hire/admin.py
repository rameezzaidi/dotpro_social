from django.contrib import admin, messages

from . import services
from .models import Contract, Gig, Milestone, Proposal, TalentProfile, TalentUnlock


@admin.register(Milestone)
class MilestoneAdmin(admin.ModelAdmin):
    list_display = ("contract", "title", "amount", "status", "disputed_by", "submitted_at")
    list_filter = ("status",)
    actions = ["pay_freelancer", "refund_client"]

    def _resolve(self, request, qs, pay):
        n = 0
        for m in qs.filter(status="disputed"):
            try:
                services.resolve_dispute(m, request.user, pay)
                n += 1
            except services.HireError as e:
                self.message_user(request, str(e), messages.ERROR)
        self.message_user(request, "%d dispute(s) resolved." % n)

    @admin.action(description="Resolve dispute: pay the freelancer (minus fee)")
    def pay_freelancer(self, request, qs):
        self._resolve(request, qs, True)

    @admin.action(description="Resolve dispute: refund the client")
    def refund_client(self, request, qs):
        self._resolve(request, qs, False)


for m in (Gig, Proposal, Contract, TalentProfile, TalentUnlock):
    admin.site.register(m)


from .models import ResultHire  # noqa: E402


@admin.register(ResultHire)
class ResultHireAdmin(admin.ModelAdmin):
    list_display = ("id", "employer", "candidate", "position", "fee", "status", "started")
    list_filter = ("status",)
    actions = ["hire_stuck", "hire_failed"]

    def _run(self, request, qs, ok):
        for r in qs.filter(status="disputed"):
            try:
                services.result_resolve(r, request.user, ok)
            except services.HireError as e:
                self.message_user(request, str(e), messages.ERROR)

    @admin.action(description="Disputed: the hire stuck (charge the success fee)")
    def hire_stuck(self, request, qs):
        self._run(request, qs, True)

    @admin.action(description="Disputed: the candidate left (refund the employer)")
    def hire_failed(self, request, qs):
        self._run(request, qs, False)
