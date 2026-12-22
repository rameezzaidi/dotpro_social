"""Upload checks for project screenshots and certificate files: extension, size and real file signature."""
import os

from django.conf import settings
from django.utils.translation import gettext as _

from feed.media import IMAGE, _magic_ok

MAX_GALLERY = 8


def check(f, allow_pdf=False):
    """-> error text or ''"""
    ext = os.path.splitext(f.name)[1].lower().lstrip(".")
    ok = IMAGE | ({"pdf"} if allow_pdf else set())
    if ext not in ok:
        return _("“%(n)s”: allowed types are %(t)s.") % {"n": f.name[:50], "t": ", ".join(sorted(e.upper() for e in ok))}
    if f.size > settings.MAX_IMAGE_MB * 1024 * 1024 * (2 if allow_pdf else 1):
        return _("“%(n)s” is too large.") % {"n": f.name[:50]}
    if not _magic_ok(f, ext):
        return _("“%(n)s” does not look like a valid %(e)s file.") % {"n": f.name[:50], "e": ext.upper()}
    return ""
