"""Shrink uploaded pictures so pages, profiles, covers and stories open fast (and fit inside Vercel's request limit)."""
import io
import os

from django.core.files.base import ContentFile
from django.db.models.signals import pre_save
from PIL import Image, ImageOps

# (app.Model, field, longest side in pixels)
SPECS = [
    ("accounts.User", "avatar", 600),
    ("accounts.User", "banner", 1600),
    ("accounts.CoverImage", "image", 1600),
    ("articles.Article", "cover", 1600),
    ("feed.Post", "image", 1600),
    ("feed.Story", "image", 1280),
    ("chat.Message", "attachment", 1280),
    ("community.Group", "cover", 1600),
    ("careers.Company", "logo", 600),
    ("proof.Project", "cover", 1600),
    ("proof.ProjectImage", "image", 1600),
]
QUALITY = 80


def optimize(upload, max_side, quality=QUALITY):
    """Return (bytes, extension) for a smaller copy of an image, or None when the original should be kept."""
    try:
        upload.seek(0)
        raw = upload.read()
        im = Image.open(io.BytesIO(raw))
        if getattr(im, "is_animated", False) or im.format not in ("JPEG", "PNG", "WEBP", "MPO", "BMP", "TIFF"):
            return None
        im = ImageOps.exif_transpose(im)               # phones store the rotation in EXIF; apply it, then drop the EXIF
        resized = max(im.size) > max_side
        if not resized and len(raw) < 150 * 1024:      # already small: re-encoding only loses quality
            return None
        if resized:
            im.thumbnail((max_side, max_side), Image.LANCZOS)
        has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        out = io.BytesIO()
        if has_alpha:
            im.convert("RGBA").save(out, "WEBP", quality=quality, method=4)
            ext = ".webp"
        else:
            im.convert("RGB").save(out, "JPEG", quality=quality, optimize=True, progressive=True)
            ext = ".jpg"
        data = out.getvalue()
        if not resized and len(data) >= len(raw):      # already small: do not make it bigger
            return None
        return data, ext
    except Exception:
        return None


def _handler(field_name, max_side):
    def on_save(sender, instance, **kwargs):
        f = getattr(instance, field_name, None)
        if not f or getattr(f, "_committed", True):    # nothing new was uploaded
            return
        res = optimize(f, max_side)
        if res is None:
            try:
                f.seek(0)
            except Exception:
                pass
            return
        data, ext = res
        stem = os.path.splitext(os.path.basename(f.name))[0] or "image"
        setattr(instance, field_name, ContentFile(data, name=stem + ext))
    return on_save


def connect():
    from django.apps import apps
    for label, field, side in SPECS:
        model = apps.get_model(label)
        pre_save.connect(_handler(field, side), sender=model, weak=False, dispatch_uid="img-%s-%s" % (label, field))
