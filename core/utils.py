from django.conf import settings
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.utils.translation import gettext as _
from django.utils.http import url_has_allowed_host_and_scheme


def safe_redirect(request, default="feed:home", **kwargs):
    """`next` param ya referer par wapas bhejta hai, sirf agar wo isi site ka ho."""
    target = request.POST.get("next") or request.GET.get("next") or request.META.get("HTTP_REFERER")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect(default, **kwargs)


def safe_next(request, fallback):
    """Value of POST/GET `next` if it points to this site, else `fallback` (a URL, model instance or view name).
    Blocks open redirects such as //evil.com, /\\evil.com and https://evil.com."""
    target = request.POST.get("next") or request.GET.get("next") or ""
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return target
    return fallback


def validate_image_size(f):
    limit = getattr(settings, "MAX_IMAGE_MB", 5) * 1024 * 1024
    if f and f.size > limit:
        raise ValidationError(_("Image must be smaller than %(mb)s MB.") % {"mb": settings.MAX_IMAGE_MB})
