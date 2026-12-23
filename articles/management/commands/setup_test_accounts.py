"""Create two ready-made test accounts for trying article donations: a writer (with a published article) and a reader (with wallet credit).

    python manage.py setup_test_accounts                  # random passwords, printed once
    python manage.py setup_test_accounts --password "MyTest#2026" --credit 100
"""
import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from articles.models import Article
from creator import services


class Command(BaseCommand):
    help = "Create test writer/reader accounts for the article donation feature."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="", help="Password for both accounts (default: random, printed once)")
        parser.add_argument("--credit", type=int, default=100, help="Wallet credit given to the reader (test money)")

    def handle(self, *args, **o):
        U = get_user_model()
        pw = o["password"] or secrets.token_urlsafe(9)
        out = []
        for email, first, last in (("writer@test.pronet", "Test", "Writer"), ("reader@test.pronet", "Test", "Reader")):
            u, created = U.objects.get_or_create(email=email, defaults={"first_name": first, "last_name": last})
            u.set_password(pw)
            u.is_active = True
            u.save()
            out.append((email, u))
        writer, reader = out[0][1], out[1][1]
        if not Article.objects.filter(author=writer, slug="test-article-for-donations").exists():
            Article.objects.create(author=writer, title="Test article for donations", slug="test-article-for-donations",
                                   subtitle="Use this to try the Support the author box",
                                   body="<p>This is a test article. Open it as the reader account and donate $5 or more.</p>",
                                   status=Article.PUBLISHED, published_at=timezone.now(), reading_minutes=1, word_count=20)
        services.wallet_for(reader)
        from creator.models import Wallet
        Wallet.objects.filter(user=reader).update(balance=o["credit"])
        self.stdout.write(self.style.SUCCESS("Test accounts ready:"))
        for email, _u in out:
            self.stdout.write(f"  {email}   password: {pw}")
        self.stdout.write(f"Reader wallet: {o['credit']} (test money).  Article: /articles/test-article-for-donations/")
        self.stdout.write("Card test (when Stripe TEST keys are set): card 4242 4242 4242 4242, any future date, any CVC.")
