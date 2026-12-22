from django.core.management.base import BaseCommand

from hire import services


class Command(BaseCommand):
    help = "Pay out milestones whose submitted work the client has ignored for 7 days. Run daily."

    def handle(self, *a, **k):
        self.stdout.write("%d milestone(s) auto-released." % services.auto_release_overdue())
