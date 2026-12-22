from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts import lookup as lk
from accounts.models import Education, Experience, Skill, User

WD_SEARCH = {"search": [
    {"id": "Q13371", "label": "Harvard University", "description": "private university in Cambridge, Massachusetts"},
    {"id": "Q95", "label": "Google", "description": "American technology company"},
    {"id": "Q1", "label": "Harvard Business Review", "description": "magazine"},
]}
WD_ENT = {"entities": {
    "Q13371": {"claims": {"P154": [{"mainsnak": {"datavalue": {"value": "Harvard shield wreath.svg"}}}]}},
    "Q95": {"claims": {"P856": [{"mainsnak": {"datavalue": {"value": "https://www.google.com/"}}}]}},
}}


def fake_get_json(params):
    return WD_SEARCH if params["action"] == "wbsearchentities" else WD_ENT


class SuggestTests(TestCase):
    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user(email="s@t.t", password="pw12345678", first_name="Sam", last_name="Lee")
        self.client.force_login(self.u)

    def test_skill_suggestions_rank_and_exclude_own(self):
        Skill.objects.create(user=self.u, name="Python")
        names = [i["name"] for i in self.client.get(reverse("accounts:lookup", args=["skill"]) + "?q=py").json()["items"]]
        self.assertNotIn("Python", names)
        self.assertIn("PyTorch", names)
        names = [i["name"] for i in self.client.get(reverse("accounts:lookup", args=["skill"]) + "?q=larav").json()["items"]]
        self.assertEqual(names[0], "Laravel")

    def test_skill_includes_what_members_use(self):
        other = User.objects.create_user(email="o@t.t", password="pw12345678", first_name="O", last_name="X")
        Skill.objects.create(user=other, name="Qlik Sense")
        names = [i["name"] for i in self.client.get(reverse("accounts:lookup", args=["skill"]) + "?q=qlik").json()["items"]]
        self.assertEqual(names, ["Qlik Sense"])

    def test_school_logo_from_web(self):
        with mock.patch.object(lk, "_get_json", side_effect=fake_get_json):
            items = self.client.get(reverse("accounts:lookup", args=["school"]) + "?q=harvard").json()["items"]
        self.assertEqual([i["name"] for i in items], ["Harvard University"])   # the magazine and the company are filtered out
        self.assertTrue(items[0]["logo"].startswith("https://commons.wikimedia.org/wiki/Special:FilePath/Harvard_shield_wreath.svg"))

    def test_company_logo_falls_back_to_favicon(self):
        with mock.patch.object(lk, "_get_json", side_effect=fake_get_json):
            items = self.client.get(reverse("accounts:lookup", args=["company"]) + "?q=google").json()["items"]
        self.assertEqual(items[0]["name"], "Google")
        self.assertIn("favicons?domain=www.google.com", items[0]["logo"])

    def test_offline_falls_back_to_member_names(self):
        Experience.objects.create(user=self.u, title="Dev", company="Nexora Labs", start_date="2024-01-01", is_current=True)
        with mock.patch.object(lk, "_get_json", side_effect=OSError("no internet")):
            items = self.client.get(reverse("accounts:lookup", args=["company"]) + "?q=nexo").json()["items"]
        self.assertEqual([i["name"] for i in items], ["Nexora Labs"])

    def test_results_are_cached(self):
        with mock.patch.object(lk, "_get_json", side_effect=fake_get_json) as m:
            self.client.get(reverse("accounts:lookup", args=["school"]) + "?q=harvard")
            self.client.get(reverse("accounts:lookup", args=["school"]) + "?q=harvard")
        self.assertEqual(m.call_count, 2)  # search + entities once, second request served from cache

    def test_logo_allow_list(self):
        self.assertTrue(lk.is_allowed_logo("https://commons.wikimedia.org/wiki/Special:FilePath/X.svg?width=128"))
        self.assertTrue(lk.is_allowed_logo("https://www.google.com/s2/favicons?domain=a.com&sz=128"))
        for bad in ("http://commons.wikimedia.org/x.png", "https://evil.example/pixel.png", "https://www.google.com/other", "javascript:alert(1)"):
            self.assertFalse(lk.is_allowed_logo(bad), bad)

    def test_saved_logo_is_validated_and_shown(self):
        good = "https://commons.wikimedia.org/wiki/Special:FilePath/Logo.svg?width=128"
        data = {"school": "Harvard University", "degree": "BS", "field_of_study": "CS", "start_year": 2013, "end_year": 2017, "logo_url": good}
        self.client.post(reverse("accounts:section_add", args=["education"]), data)
        self.assertEqual(Education.objects.get().logo_url, good)
        self.assertContains(self.client.get(self.u.get_absolute_url()), good)
        data.update(school="Other Uni", logo_url="https://evil.example/track.png")
        self.client.post(reverse("accounts:section_add", args=["education"]), data)
        self.assertEqual(Education.objects.get(school="Other Uni").logo_url, "")

    def test_experience_logo_saved_and_form_pages_load(self):
        good = "https://www.google.com/s2/favicons?domain=nexora.io&sz=128"
        self.client.post(reverse("accounts:section_add", args=["experience"]), {"title": "Dev", "company": "Nexora", "start_date": "2024-01-01", "is_current": "on", "logo_url": good})
        self.assertEqual(Experience.objects.get().logo_url, good)
        for sec in ("experience", "education"):
            r = self.client.get(reverse("accounts:section_add", args=[sec]))
            self.assertContains(r, "suggest.js")
            self.assertContains(r, 'data-suggest="%s"' % ("company" if sec == "experience" else "school"))

    def test_requires_login_and_bad_kind(self):
        self.assertEqual(self.client.get(reverse("accounts:lookup", args=["nope"])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("accounts:lookup", args=["skill"])).status_code, 302)


class CitySuggestTests(TestCase):
    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user(email="c@t.t", password="pw12345678", first_name="Cy", last_name="Lee")
        self.client.force_login(self.u)
        self.url = reverse("accounts:lookup", args=["city"])

    def names(self, q, **extra):
        with mock.patch.object(lk, "_get_json", side_effect=OSError("offline")):
            return [i["name"] for i in self.client.get(self.url, {"q": q, **extra}).json()["items"]]

    def test_builtin_cities_ranked_and_offline(self):
        n = self.names("kar")
        self.assertEqual(n[0], "Karachi, Pakistan")
        self.assertEqual(self.names("lah")[0], "Lahore, Pakistan")
        self.assertEqual(self.names("duba")[0], "Dubai, United Arab Emirates")
        self.assertIn("Rawalpindi, Pakistan", self.names("pindi"))      # loose contains-match still found
        self.assertEqual(self.names("zzzzqq"), [])

    def test_places_members_used_show_up(self):
        User.objects.filter(pk=self.u.pk).update(location="Kotli Sattian, Pakistan")
        self.assertIn("Kotli Sattian, Pakistan", self.names("kotli"))

    def test_online_lookup_only_when_few_matches_and_filters_non_places(self):
        fake = {"search": [{"id": "Q1", "label": "Chitral", "description": "city in Khyber Pakhtunkhwa, Pakistan"},
                           {"id": "Q2", "label": "Chitral Gol", "description": "national park"}]}
        with mock.patch.object(lk, "_get_json", return_value=fake) as m:
            items = [i["name"] for i in self.client.get(self.url, {"q": "chitral"}).json()["items"]]
            self.client.get(self.url, {"q": "chitral"})                 # cached
            self.assertEqual(m.call_count, 1)
        self.assertEqual(items, ["Chitral, Pakistan"])
        with mock.patch.object(lk, "_get_json") as m:                   # plenty of built-in hits: no web call
            self.client.get(self.url, {"q": "kar"})
            m.assert_not_called()

    def test_empty_query_gives_defaults(self):
        self.assertTrue(self.names(""))

    def test_skill_filter_mode_includes_own_skills(self):
        Skill.objects.create(user=self.u, name="Python")
        sk = reverse("accounts:lookup", args=["skill"])
        self.assertNotIn("Python", [i["name"] for i in self.client.get(sk, {"q": "pyth"}).json()["items"]])
        self.assertIn("Python", [i["name"] for i in self.client.get(sk, {"q": "pyth", "all": "1"}).json()["items"]])

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url, {"q": "kar"}).status_code, 302)

    def test_inputs_are_wired(self):
        page = self.client.get(reverse("accounts:search")).content.decode()
        self.assertIn('data-suggest="city"', page)
        self.assertIn('data-suggest="skill"', page)
        self.assertIn("js/suggest.js", page)
        self.assertIn('data-suggest="city"', self.client.get(reverse("accounts:profile_edit")).content.decode())
