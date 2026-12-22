from django.core.management.base import BaseCommand

from proof.models import Assessment, Question
from proof.seed import seed


class Command(BaseCommand):
    help = "Ready-made skill tests (Python, SQL, Digital Marketing, Project Management) add karta hai."

    def handle(self, *args, **opts):
        seed(Assessment, Question)
        self.stdout.write(self.style.SUCCESS(f"{Assessment.objects.count()} assessments ready."))
