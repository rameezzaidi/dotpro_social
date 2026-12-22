from django.core.management.base import BaseCommand

from hire import services


class Command(BaseCommand):
    help = "Settle Pay-per-Result hires (run daily)."

    def handle(self, *a, **k):
        self.stdout.write("%d hire(s) settled." % services.settle_results())
