import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

DEMO_EMAILS = ["admin@pronet.test", "moderator@pronet.test"]


class Command(BaseCommand):
    help = "Give the public demo admin/moderator accounts a new random password (printed once). Use --all-demo to also reset every *@demo.pronet account. Use --deactivate to switch the demo staff accounts off instead."

    def add_arguments(self, parser):
        parser.add_argument("--all-demo", action="store_true")
        parser.add_argument("--deactivate", action="store_true")

    def handle(self, *args, **opts):
        User = get_user_model()
        qs = User.objects.filter(email__in=DEMO_EMAILS)
        if opts["all_demo"]:
            qs = User.objects.filter(email__in=DEMO_EMAILS) | User.objects.filter(email__endswith="@demo.pronet")
        for u in qs:
            if opts["deactivate"]:
                u.is_active = False
                u.save(update_fields=["is_active"])
                self.stdout.write(f"deactivated {u.email}")
            else:
                pw = secrets.token_urlsafe(12)
                u.set_password(pw)
                u.save(update_fields=["password"])
                self.stdout.write(f"{u.email}  new password: {pw}")
        if not qs:
            self.stdout.write("No demo accounts found.")
