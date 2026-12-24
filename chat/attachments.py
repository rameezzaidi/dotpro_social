"""Files sent in chat: photos and common documents only, size-limited, names cleaned, photos verified as real images."""
import io
import os
import re
from dataclasses import dataclass

from django.conf import settings
from django.utils.translation import gettext as _

IMAGE_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}
DOC_EXTS = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "rtf", "odt"}
ALLOWED_TEXT = ", ".join(sorted(set(IMAGE_TYPES) | DOC_EXTS))


class AttachmentError(Exception):
    pass


@dataclass
class Checked:
    file: object
    name: str
    kind: str
    size: int


def max_bytes():
    return int(getattr(settings, "CHAT_MAX_FILE_MB", 4)) * 1024 * 1024


def clean_name(raw):
    name = os.path.basename((raw or "file").replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "", name).strip(". ")
    return (name or "file")[:120]


def check(upload):
    """Returns Checked or raises AttachmentError."""
    if upload is None:
        return None
    name = clean_name(upload.name)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if upload.size <= 0:
        raise AttachmentError(_("That file is empty."))
    if upload.size > max_bytes():
        raise AttachmentError(_("The file is too large. The limit is %(mb)s MB.") % {"mb": max_bytes() // (1024 * 1024)})
    if ext in IMAGE_TYPES:
        from PIL import Image

        try:
            upload.seek(0)
            im = Image.open(io.BytesIO(upload.read()))
            im.verify()
            if im.format not in ("JPEG", "PNG", "WEBP", "GIF"):
                raise ValueError
        except Exception:
            raise AttachmentError(_("That picture could not be read."))
        upload.seek(0)
        return Checked(upload, name, "image", upload.size)
    if ext in DOC_EXTS:
        upload.seek(0)
        head = upload.read(8)
        upload.seek(0)
        if ext == "pdf" and not head.startswith(b"%PDF"):
            raise AttachmentError(_("That PDF could not be read."))
        if ext in ("docx", "xlsx", "pptx", "odt") and not head.startswith(b"PK"):
            raise AttachmentError(_("That file looks damaged."))
        return Checked(upload, name, "file", upload.size)
    raise AttachmentError(_("This file type is not allowed. You can send: %(t)s.") % {"t": ALLOWED_TEXT})


def content_type(stored_name):
    ext = stored_name.rsplit(".", 1)[-1].lower() if "." in stored_name else ""
    return IMAGE_TYPES.get(ext)
