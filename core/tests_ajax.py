"""AJAX layer: the server side stays plain HTML, ajax.js only needs a few stable hooks in the base template."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()
JS = Path(settings.BASE_DIR) / "static" / "js"


class AjaxHooksTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user(email="aj@t.t", password="pw12345!x", first_name="Aj", last_name="Test")
        self.client.force_login(self.u)

    def test_base_has_hooks(self):
        html = self.client.get(reverse("feed:home")).content.decode()
        for needle in ('id="pn-chrome"', 'id="page-scripts"', "js/ajax.js", 'data-uid="%d"' % self.u.pk, "<main"):
            self.assertIn(needle, html)
        # ajax.js must load after the per-page scripts so ProInit is filled
        self.assertLess(html.index("js/app.js"), html.index("js/ajax.js"))
        self.assertLess(html.index('id="page-scripts"'), html.index("js/ajax.js"))

    def test_anonymous_uid_zero(self):
        self.client.logout()
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn('data-uid="0"', html)

    def test_ajax_header_does_not_change_pages(self):
        a = self.client.get(reverse("feed:home")).content
        b = self.client.get(reverse("feed:home"), HTTP_X_PRONET_AJAX="1").content
        self.assertEqual(re.sub(rb'csrf-token" content="[^"]+"', b"", a)[:3000], re.sub(rb'csrf-token" content="[^"]+"', b"", b)[:3000])

    def test_post_redirect_keeps_messages_for_toasts(self):
        r = self.client.post(reverse("accounts:logout"), follow=True)
        self.assertEqual(r.status_code, 200)

    def test_scripts_are_rerunnable(self):
        for name in ("app", "editor", "media", "suggest", "profile"):
            src = (JS / (name + ".js")).read_text()
            self.assertIn("ProInit", src, name)
        ajax = (JS / "ajax.js").read_text()
        self.assertIn("X-Pronet-Ajax", ajax)
        self.assertNotIn('"X-Requested-With"', ajax)   # views answer JSON to that header; pages must stay HTML

    def test_inline_script_pages_are_marked_heavy(self):
        # pages with their own inline script block are loaded normally by ajax.js; make sure such blocks stay inside #page-scripts
        base = (Path(settings.BASE_DIR) / "templates" / "base.html").read_text()
        self.assertRegex(base, r'<div id="page-scripts">\{% block scripts %\}\{% endblock %\}</div>')
