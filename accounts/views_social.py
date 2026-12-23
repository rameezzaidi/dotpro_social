"""Optional "Continue with Google" sign-in (switched on by GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)."""
import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
INFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def _enabled():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def _redirect_uri(request):
    base = settings.SITE_URL or f"{request.scheme}://{request.get_host()}"
    return base + reverse("accounts:google_callback")


def google_start(request):
    if not _enabled():
        messages.error(request, _("Google sign-in is not enabled."))
        return redirect("accounts:login")
    state = secrets.token_urlsafe(24)
    request.session["google_state"] = state
    q = urlencode({"client_id": settings.GOOGLE_CLIENT_ID, "redirect_uri": _redirect_uri(request), "response_type": "code",
                   "scope": "openid email profile", "state": state, "prompt": "select_account"})
    return redirect(f"{AUTH_URL}?{q}")


def google_callback(request):
    import requests

    if not _enabled():
        return redirect("accounts:login")
    state = request.session.pop("google_state", "")
    if not state or state != request.GET.get("state") or not request.GET.get("code"):
        messages.error(request, _("Google sign-in failed. Please try again."))
        return redirect("accounts:login")
    try:
        tok = requests.post(TOKEN_URL, data={"code": request.GET["code"], "client_id": settings.GOOGLE_CLIENT_ID,
                            "client_secret": settings.GOOGLE_CLIENT_SECRET, "redirect_uri": _redirect_uri(request),
                            "grant_type": "authorization_code"}, timeout=10).json()
        info = requests.get(INFO_URL, headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=10).json()
    except Exception:
        messages.error(request, _("Google sign-in failed. Please try again."))
        return redirect("accounts:login")
    email = (info.get("email") or "").lower()
    if not email or not info.get("email_verified"):
        messages.error(request, _("Google did not share a verified email address."))
        return redirect("accounts:login")
    User = get_user_model()
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        user = User.objects.create_user(email, password=None, first_name=(info.get("given_name") or "")[:150], last_name=(info.get("family_name") or "")[:150])
        user.set_unusable_password()
        user.save()
        messages.success(request, _("Welcome to ProNet! Let's complete your profile."))
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("accounts:profile_edit")
    if not user.is_active:
        messages.error(request, _("This account is not active."))
        return redirect("accounts:login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("feed:home")
