from django.contrib import admin, messages

from . import services
from .models import Booking, MentorProfile


@admin.register(MentorProfile)
class MentorAdmin(admin.ModelAdmin):
    list_display = ("user", "headline", "price", "active")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "mentor", "mentee", "price", "status", "when")
    list_filter = ("status",)
    actions = ["pay_mentor", "refund_mentee"]

    def _run(self, request, qs, pay):
        for b in qs.filter(status="disputed"):
            try:
                services.resolve_dispute(b, request.user, pay)
            except services.MentorError as e:
                self.message_user(request, str(e), messages.ERROR)

    @admin.action(description="Disputed: pay the mentor")
    def pay_mentor(self, request, qs):
        self._run(request, qs, True)

    @admin.action(description="Disputed: refund the mentee")
    def refund_mentee(self, request, qs):
        self._run(request, qs, False)
