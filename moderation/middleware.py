from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from . import services

# Even a suspended or banned user must be able to read the decision, appeal it and sign out.
ALLOWED = ("/static/", "/media/", "/account/", "/moderation/evidence/", "/logout/", "/i18n/set/")
SAFE = {"GET", "HEAD", "OPTIONS"}


class ModerationMiddleware:
    """Suspended / banned accounts are sent to the decision page. Read-only accounts can browse but not change anything."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            services.maybe_expire()
            if user.restriction and user.restricted_until and user.restricted_until <= timezone.now():
                services.expire_due()
            if user.restriction:
                user.refresh_from_db(fields=["restriction", "restricted_until"])
            kind = user.restriction
            path = request.path
            if kind and not user.is_staff and not path.startswith(ALLOWED):
                ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
                if kind in ("suspend", "ban"):
                    if ajax:
                        return JsonResponse({"error": _("Your account is restricted."), "redirect": reverse("moderation:restricted")}, status=403)
                    return redirect("moderation:restricted")
                if kind == "limit" and request.method not in SAFE:
                    msg = _("Your account is in read-only mode, so this action is not available right now.")
                    if ajax:
                        return JsonResponse({"error": msg}, status=403)
                    messages.error(request, msg)
                    return redirect(request.META.get("HTTP_REFERER") or reverse("moderation:restricted"))
        return self.get_response(request)
