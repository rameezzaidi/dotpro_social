import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from accounts.models import User
from core import imaging


def jpeg(w, h, color=(200, 30, 60), exif_rot=False):
    im = Image.new("RGB", (w, h))
    px = im.load()
    for x in range(0, w, 7):
        for y in range(0, h, 7):
            px[x, y] = ((x * 7) % 255, (y * 5) % 255, (x + y) % 255)   # noisy so it is not tiny
    b = io.BytesIO(); im.save(b, "JPEG", quality=98); return b.getvalue()


class ImagingTests(TestCase):
    def test_big_photo_is_resized_and_smaller(self):
        raw = jpeg(3200, 2000)
        data, ext = imaging.optimize(io.BytesIO(raw), 1600)
        im = Image.open(io.BytesIO(data))
        self.assertEqual(max(im.size), 1600)
        self.assertEqual(ext, ".jpg")
        self.assertLess(len(data), len(raw) / 2)

    def test_transparent_png_keeps_transparency_as_webp(self):
        im = Image.new("RGBA", (2400, 800), (255, 0, 0, 0)); b = io.BytesIO(); im.save(b, "PNG")
        data, ext = imaging.optimize(io.BytesIO(b.getvalue()), 600)
        out = Image.open(io.BytesIO(data))
        self.assertEqual(ext, ".webp"); self.assertEqual(out.mode, "RGBA"); self.assertEqual(max(out.size), 600)

    def test_small_image_is_left_alone_and_gif_and_garbage_are_ignored(self):
        small = Image.new("RGB", (40, 40), (1, 2, 3)); b = io.BytesIO(); small.save(b, "JPEG", quality=30)
        self.assertIsNone(imaging.optimize(io.BytesIO(b.getvalue()), 1600))
        g = io.BytesIO(); Image.new("P", (10, 10)).save(g, "GIF")
        self.assertIsNone(imaging.optimize(io.BytesIO(g.getvalue()), 1600))
        self.assertIsNone(imaging.optimize(io.BytesIO(b"not an image"), 1600))

    def test_saving_a_profile_banner_compresses_the_stored_file(self):
        u = User.objects.create_user(email="img@t.com", password="x12345678", first_name="I", last_name="M")
        raw = jpeg(3000, 1200)
        u.banner = SimpleUploadedFile("big.jpg", raw, content_type="image/jpeg")
        u.save()
        u.refresh_from_db()
        self.assertTrue(u.banner.name.endswith(".jpg"))
        self.assertLess(u.banner.size, len(raw) / 2)
        self.assertEqual(max(Image.open(u.banner.open()).size), 1600)
        # saving again without a new upload must not touch the file
        name = u.banner.name; u.save(); self.assertEqual(User.objects.get(pk=u.pk).banner.name, name)
