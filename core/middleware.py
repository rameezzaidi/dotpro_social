from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone, translation


class UserPreferencesMiddleware:
    """Login user ki language aur timezone activate karta hai.
    Anonymous visitor ke liye: language = cookie/browser (LocaleMiddleware), timezone = 'pn_tz' cookie (browser se)."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.languages = {code for code, _ in settings.LANGUAGES}

    def __call__(self, request):
        user = getattr(request, "user", None)
        tzname = None
        if user is not None and user.is_authenticated:
            if user.language in self.languages:
                translation.activate(user.language)
                request.LANGUAGE_CODE = user.language
            tzname = user.timezone
        else:
            tzname = request.COOKIES.get("pn_tz")
        try:
            timezone.activate(ZoneInfo(tzname)) if tzname else timezone.deactivate()
        except Exception:
            timezone.deactivate()
        return self.get_response(request)
