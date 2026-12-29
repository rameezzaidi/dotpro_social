from unittest import mock

from django.db import ProgrammingError
from django.test import TestCase
from django.urls import reverse

from accounts.models import Skill, User
from notifications.models import Notification

from .birthdays import local_today
from .models import Birthday, BirthdayWish, Connection
from .services import skill_matches


def make(email, *skills):
    u = User.objects.create_user(email, "pass-12345!", first_name=email.split("@")[0], last_name="T")
    for s in skills:
        Skill.objects.create(user=u, name=s)
    return u


class SkillMatchTests(TestCase):
    def test_ranked_by_shared_skills_ignoring_case_and_skipping_connections(self):
        me = make("me@x.com", "Python", "Django", "SQL")
        two = make("two@x.com", "python", "DJANGO")
        one = make("one@x.com", "sql")
        make("none@x.com", "Cooking")
        friend = make("friend@x.com", "Python")
        Connection.objects.create(sender=me, receiver=friend, status=Connection.ACCEPTED)
        found = skill_matches(me, 10)
        self.assertEqual([p.id for p in found], [two.id, one.id])
        self.assertEqual(found[0].shared_skills, ["DJANGO", "python"])
        self.client.force_login(me)
        self.assertContains(self.client.get(reverse("network:index")), "People who match your skills")
        self.assertContains(self.client.get(reverse("feed:home")), "DJANGO")


class BirthdayTests(TestCase):
    def setUp(self):
        self.me, self.friend, self.stranger = make("me@x.com"), make("friend@x.com"), make("other@x.com")
        Connection.objects.create(sender=self.me, receiver=self.friend, status=Connection.ACCEPTED)
        today = local_today(self.friend)
        self.row = Birthday.objects.create(user=self.friend, day=today.day, month=today.month)

    def wish(self, who, text="Many happy returns"):
        self.client.force_login(who)
        return self.client.post(reverse("network:birthday_wish", args=[self.friend.id]), {"message": text})

    def test_connection_wishes_once_and_friend_is_told(self):
        self.client.force_login(self.me)
        self.assertContains(self.client.get(reverse("feed:home")), "Birthdays today")
        self.wish(self.me)
        self.wish(self.me, "again")
        self.assertEqual(BirthdayWish.objects.count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.friend, kind="birthday_wish").count(), 1)
        self.client.force_login(self.friend)
        self.assertContains(self.client.get(reverse("network:birthdays")), "Many happy returns")
        self.assertContains(self.client.get(reverse("feed:home")), "Happy birthday, friend")

    def test_strangers_and_hidden_birthdays_get_no_wish(self):
        self.wish(self.stranger)
        self.row.visibility = "hidden"
        self.row.save()
        self.wish(self.me)
        self.assertEqual(BirthdayWish.objects.count(), 0)

    def test_save_rejects_impossible_date(self):
        self.client.force_login(self.me)
        self.client.post(reverse("network:birthday_save"), {"day": "31", "month": "2"})
        self.assertFalse(Birthday.objects.filter(user=self.me).exists())
        self.client.post(reverse("network:birthday_save"), {"day": "29", "month": "2"})
        self.assertTrue(Birthday.objects.filter(user=self.me, day=29, month=2).exists())

    def test_home_and_page_work_before_the_tables_exist(self):
        self.client.force_login(self.me)
        with mock.patch("django.db.models.query.QuerySet._fetch_all", autospec=True, side_effect=self._no_tables()):
            self.assertEqual(self.client.get(reverse("feed:home")).status_code, 200)
            self.assertEqual(self.client.get(reverse("network:birthdays")).status_code, 200)

    def _no_tables(self):
        from django.db.models.query import QuerySet

        real = QuerySet._fetch_all

        def fetch(qs):
            if qs.model in (Birthday, BirthdayWish):
                raise ProgrammingError("relation does not exist")
            return real(qs)

        return fetch
