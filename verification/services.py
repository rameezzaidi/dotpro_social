import hashlib
import hmac
import random
import re
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.utils import timezone

PEPPER = getattr(settings, "VERIFICATION_ID_PEPPER", settings.SECRET_KEY)
CHALLENGE_TTL = timedelta(minutes=15)
DIRECTIONS = ["left", "right", "up", "down"]
MAX_ATTEMPTS_PER_DAY = 3
MAX_VIDEO_BYTES = 30 * 1024 * 1024
MAX_IMAGE_BYTES = 8 * 1024 * 1024


class IDError(ValueError):
    pass


def normalise_id(doc_type, raw):
    """Clean the number and check its shape. Returns the canonical string."""
    s = (raw or "").strip()
    if doc_type == "cnic":
        digits = re.sub(r"\D", "", s)
        if len(digits) != 13:
            raise IDError("A CNIC has 13 digits (for example 42101-1234567-1).")
        return digits
    s = re.sub(r"[\s\-/]", "", s).upper()
    if doc_type == "passport":
        if not re.fullmatch(r"[A-Z0-9]{6,9}", s):
            raise IDError("Enter a valid passport number (6 to 9 letters or digits).")
        return s
    if doc_type == "license":
        if not re.fullmatch(r"[A-Z0-9]{5,20}", s):
            raise IDError("Enter a valid driving licence number (5 to 20 letters or digits).")
        return s
    raise IDError("Choose a document type.")


def hash_id(doc_type, number):
    return hmac.new(PEPPER.encode(), f"{doc_type}:{number}".encode(), hashlib.sha256).hexdigest()


def new_challenge():
    """Random order that a pre-recorded video cannot predict: look straight, then 3 distinct random directions."""
    steps = random.sample(DIRECTIONS, 3)
    return ["straight"] + steps


def sign_challenge(user_id, steps):
    return signing.dumps({"u": user_id, "s": steps, "n": random.getrandbits(48)}, salt="pronet-verify")


def check_challenge(token, user_id, steps):
    try:
        data = signing.loads(token, salt="pronet-verify", max_age=int(CHALLENGE_TTL.total_seconds()))
    except signing.BadSignature:
        return False
    return data.get("u") == user_id and data.get("s") == steps


def looks_like_video(head: bytes):
    return head[:4] == b"\x1a\x45\xdf\xa3" or head[4:8] == b"ftyp"  # WebM/Matroska or MP4/MOV


def looks_like_image(head: bytes):
    return head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")


def attempts_today(user):
    from .models import IdentityVerification

    return IdentityVerification.objects.filter(user=user, created__gte=timezone.now() - timedelta(days=1)).count()


def purge_files(v):
    """Delete the sensitive files once a decision is made (the ID number itself is never stored)."""
    for f in ("document", "selfie", "video"):
        field = getattr(v, f)
        if field:
            field.delete(save=False)
    v.files_purged = True
    v.save(update_fields=["document", "selfie", "video", "files_purged"])
