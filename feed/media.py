"""Post attachments: allowed types, size limits, simple content (magic byte) checks and saving."""
import os

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

IMAGE = {"jpg", "jpeg", "png", "gif", "webp"}
WEB_VIDEO = {"mp4", "webm", "ogv", "m4v"}          # play in every browser as they are
VIDEO = WEB_VIDEO | {"mov", "avi", "mkv", "wmv", "flv", "3gp", "3g2", "mpg", "mpeg", "mts", "m2ts", "ts", "asf", "vob", "mxf", "f4v"}
DOCUMENT = {"pdf", "ppt", "pptx", "doc", "docx", "xls", "xlsx", "txt", "csv"}
ACCEPT = ",".join("." + e for e in sorted(IMAGE | VIDEO | DOCUMENT))

ZIP_BASED = {"pptx", "docx", "xlsx"}                       # Office files are ZIP containers
OLE_BASED = {"ppt", "doc", "xls"}                          # old Office format
MAGIC = {
    "jpg": [b"\xff\xd8\xff"], "jpeg": [b"\xff\xd8\xff"], "png": [b"\x89PNG"], "gif": [b"GIF8"],
    "pdf": [b"%PDF"], "webm": [b"\x1aE\xdf\xa3"],
}


def kind_of(ext):
    if ext in IMAGE:
        return "image"
    if ext in VIDEO:
        return "video"
    if ext in DOCUMENT:
        return "document"
    return ""


def _magic_ok(f, ext):
    head = f.read(16)
    f.seek(0)
    if ext in MAGIC:
        return any(head.startswith(m) for m in MAGIC[ext])
    if ext == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if ext in ZIP_BASED:
        return head[:2] == b"PK"
    if ext in OLE_BASED:
        return head[:4] == b"\xd0\xcf\x11\xe0"
    if ext in ("mp4", "mov", "m4v", "3gp", "3g2", "f4v"):
        return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")
    if ext in ("mkv",):
        return head[:4] == b"\x1aE\xdf\xa3"
    if ext == "avi":
        return head[:4] == b"RIFF" and head[8:11] == b"AVI"
    if ext in ("wmv", "asf"):
        return head[:4] == b"0&\xb2u"
    if ext == "flv":
        return head[:3] == b"FLV"
    if ext == "ogv":
        return head[:4] == b"OggS"
    if ext in ("mpg", "mpeg", "vob"):
        return head[:3] == b"\x00\x00\x01"
    if ext in ("mts", "m2ts", "ts"):
        return len(head) >= 5 and (head[0] == 0x47 or head[4] == 0x47)
    if ext == "mxf":
        return head[:4] == b"\x06\x0e+4"
    if ext in ("txt", "csv"):
        return b"\x00" not in head
    return False


def validate_files(files):
    """Return (clean list of (file, kind, ext), errors)."""
    clean, errors = [], []
    if len(files) > settings.MAX_POST_FILES:
        errors.append(_("You can attach up to %(n)s files to one post.") % {"n": settings.MAX_POST_FILES})
        files = files[: settings.MAX_POST_FILES]
    for f in files:
        ext = os.path.splitext(f.name)[1].lower().lstrip(".")
        kind = kind_of(ext)
        if not kind:
            errors.append(_("“%(name)s”: this file type is not allowed.") % {"name": f.name[:60]})
            continue
        limit = {"image": settings.MAX_IMAGE_MB, "video": settings.MAX_VIDEO_MB, "document": settings.MAX_DOC_MB}[kind]
        if f.size > limit * 1024 * 1024:
            errors.append(_("“%(name)s” is larger than %(mb)s MB.") % {"name": f.name[:60], "mb": limit})
            continue
        if not _magic_ok(f, ext):
            errors.append(_("“%(name)s” does not look like a valid %(ext)s file.") % {"name": f.name[:60], "ext": ext.upper()})
            continue
        clean.append((f, kind, ext))
    return clean, errors


def save_media(post, items):
    from .models import PostMedia

    from . import video

    made = []
    for i, (f, kind, ext) in enumerate(items):
        m = PostMedia.objects.create(post=post, kind=kind, file=f, name=os.path.basename(f.name)[:140], size=f.size, ext=ext, order=i)
        if kind == "video":
            video.schedule(m)
        made.append(m)
    return made
