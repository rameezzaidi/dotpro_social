from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.utils import timezone
from network.models import Connection
from feed.models import Post

class Redesign(TestCase):
    def setUp(self):
        U=get_user_model()
        self.a=U.objects.create_user(email="a@t.t",password="x12345678",first_name="A",last_name="One")
        self.b=U.objects.create_user(email="b@t.t",password="x12345678",first_name="Bee",last_name="Two")
    def test_theme_hooks(self):
        self.client.force_login(self.a)
        h=self.client.get(reverse("feed:home")).content.decode()
        self.assertIn("data-theme-toggle",h); self.assertIn("pn_theme",h); self.assertIn('class="stories"',h)

    def test_story_row_has_recent_poster(self):
        Connection.objects.create(sender=self.a,receiver=self.b,status="accepted")
        Post.objects.create(author=self.b,body="hello")
        self.client.force_login(self.a)
        h=self.client.get(reverse("feed:home")).content.decode()
        self.assertIn("Bee",h); self.assertIn("story-ring",h)

    def test_reactions(self):
        from feed.models import Like
        p=Post.objects.create(author=self.b,body="hi")
        self.client.force_login(self.a); u=reverse("feed:like",args=[p.pk]); x={"HTTP_X_REQUESTED_WITH":"XMLHttpRequest"}
        r=self.client.post(u,{"kind":"love"},**x).json(); self.assertEqual((r["liked"],r["kind"],r["count"]),(True,"love",1))
        r=self.client.post(u,{"kind":"wow"},**x).json(); self.assertEqual((r["kind"],r["count"]),("wow",1))
        self.assertEqual(Like.objects.get().kind,"wow")
        r=self.client.post(u,{"kind":"bogus"},**x).json(); self.assertEqual(r["liked"],True)   # bogus -> like, badla gaya
        r=self.client.post(u,{},**x).json(); self.assertEqual(r["liked"],False)               # simple click = hata do
        h=self.client.get(reverse("feed:likes",args=[p.pk])).status_code; self.assertEqual(h,200)
        self.assertContains(self.client.get(p.get_absolute_url()),"react-pop")
