from django.core.management.base import BaseCommand

from mentor import services


class Command(BaseCommand):
    help = "Pay out confirmed mentor sessions nobody disputed and refund unanswered requests (run daily)."

    def handle(self, *a, **k):
        self.stdout.write("%d session(s) settled." % services.settle_overdue())
