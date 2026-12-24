import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .models import CoverImage, User


def pic(w=1600, h=400, color=(30, 90, 200)):
    b = io.BytesIO(); Image.new("RGB", (w, h), color).save(b, "JPEG"); return b.getvalue()


def up(name="c.jpg", **kw):
    return SimpleUploadedFile(name, pic(**kw), content_type="image/jpeg")


class CoverGalleryTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user(email="cv@t.com", password="x12345678", first_name="C", last_name="V")
        self.o = User.objects.create_user(email="cw@t.com", password="x12345678", first_name="O", last_name="W")
        self.client.force_login(self.u)

    def test_upload_adds_to_gallery_and_sets_profile_cover(self):
        r = self.client.post(reverse("accounts:covers"), {"image": up(), "use": "on"})
        self.assertRedirects(r, reverse("accounts:covers"))
        c = CoverImage.objects.get()
        self.u.refresh_from_db()
        self.assertEqual(self.u.banner.name, c.image.name)
        self.assertContains(self.client.get(reverse("accounts:covers")), "In use")
        self.assertContains(self.client.get(self.u.get_absolute_url()), c.image.url)

    def test_upload_without_use_keeps_current_cover_and_switching_works(self):
        self.client.post(reverse("accounts:covers"), {"image": up("a.jpg"), "use": "on"})
        self.client.post(reverse("accounts:covers"), {"image": up("b.jpg", color=(200, 10, 10))})
        a, b = CoverImage.objects.order_by("id")
        self.u.refresh_from_db(); self.assertEqual(self.u.banner.name, a.image.name)
        self.client.post(reverse("accounts:cover_use", args=[b.pk]))
        self.u.refresh_from_db(); self.assertEqual(self.u.banner.name, b.image.name)

    def test_delete_current_cover_clears_banner_and_remove_keeps_gallery(self):
        self.client.post(reverse("accounts:covers"), {"image": up(), "use": "on"})
        c = CoverImage.objects.get()
        self.client.post(reverse("accounts:cover_clear"))
        self.u.refresh_from_db(); self.assertFalse(self.u.banner); self.assertEqual(CoverImage.objects.count(), 1)
        self.client.post(reverse("accounts:cover_use", args=[c.pk]))
        self.client.post(reverse("accounts:cover_delete", args=[c.pk]))
        self.u.refresh_from_db(); self.assertFalse(self.u.banner); self.assertEqual(CoverImage.objects.count(), 0)

    def test_nobody_else_can_use_or_delete_my_covers(self):
        self.client.post(reverse("accounts:covers"), {"image": up(), "use": "on"})
        c = CoverImage.objects.get()
        self.client.force_login(self.o)
        self.assertEqual(self.client.post(reverse("accounts:cover_use", args=[c.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("accounts:cover_delete", args=[c.pk])).status_code, 404)
        self.assertEqual(CoverImage.objects.count(), 1)

    def test_gallery_limit_and_non_image_rejected(self):
        for i in range(CoverImage.MAX_PER_USER):
            CoverImage.objects.create(user=self.u, image=up("x%d.jpg" % i))
        self.client.post(reverse("accounts:covers"), {"image": up("more.jpg")})
        self.assertEqual(CoverImage.objects.filter(user=self.u).count(), CoverImage.MAX_PER_USER)
        self.client.post(reverse("accounts:covers"), {"image": SimpleUploadedFile("x.jpg", b"not a picture", content_type="image/jpeg")})
        self.assertEqual(CoverImage.objects.filter(user=self.u).count(), CoverImage.MAX_PER_USER)

    def test_pages_carry_cropper_hooks(self):
        r = self.client.get(reverse("accounts:covers"))
        self.assertContains(r, 'data-crop="4:1"')
        html = r.content.decode()
        self.assertLess(html.index("cropper.js"), html.index("squash.js"))      # crop first, then shrink
        self.assertContains(self.client.get(reverse("accounts:profile_edit")), 'data-crop="1:1"')
        self.assertContains(self.client.get(reverse("accounts:profile_edit")), reverse("accounts:covers"))
