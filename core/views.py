from django.conf import settings
from django.contrib.auth import get_user_model
from django.views.decorators.http import require_POST

from .utils import safe_redirect


@require_POST
def set_language(request):
    """Language switcher: cookie set karta hai aur login user ki profile me save karta hai."""
    lang = request.POST.get("language", "")
    if lang not in dict(settings.LANGUAGES):
        lang = settings.LANGUAGE_CODE
    response = safe_redirect(request, "feed:home")
    response.set_cookie(settings.LANGUAGE_COOKIE_NAME, lang, max_age=365 * 24 * 3600, samesite="Lax")
    user = request.user
    if user.is_authenticated and user.language != lang:
        get_user_model().objects.filter(pk=user.pk).update(language=lang)
    return response
