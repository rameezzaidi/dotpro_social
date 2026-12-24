from .models import Notification


def notify(recipient, actor, kind, post=None, link="", note=""):
    """Notification banata hai (apne aap ko nahi). Like par duplicate nahi banata."""
    if recipient.id == actor.id:
        return None
    if not kind.startswith("mod_"):
        from moderation.services import is_blocked_between

        if is_blocked_between(recipient, actor):  # blocked people never reach each other, not even by alerts
            return None
    if kind == "like":
        obj, _ = Notification.objects.get_or_create(
            recipient=recipient, actor=actor, kind=kind, post=post, defaults={"is_read": False}
        )
        return obj
    n = Notification.objects.create(recipient=recipient, actor=actor, kind=kind, post=post, link=link, note=note[:120])
    email_notification(n)
    whatsapp_notification(n)
    return n


QUIET_KINDS = {"cv_viewed", "like", "profile_view", "colleague_past", "mod_autohide", "mod_appeal_new", "verification_submitted"}


def email_notification(n):
    """Optional: email the person about a new notification (only when SMTP is configured and they did not opt out)."""
    from django.conf import settings

    if not getattr(settings, "EMAIL_ENABLED", False) or n.kind in QUIET_KINDS:
        return
    user = n.recipient
    if not user.email or not user.is_active or not getattr(user, "email_notifications", True):
        return
    try:
        from django.core.mail import send_mail
        from django.utils.translation import override

        with override(user.language or "en"):
            text = f"{n.actor.full_name} {n.text}"
            url = (settings.SITE_URL or "") + n.url
            send_mail(
                subject=f"ProNet: {text}"[:120],
                message=f"{text}\n\n{url}\n\nYou can turn these emails off in Settings > Language & region.",
                from_email=None,
                recipient_list=[user.email],
                fail_silently=True,
            )
    except Exception:
        pass


WA_KINDS = {"connection_request", "connection_accepted", "message", "job_alert", "comment", "mention", "reply"}


def clean_phone(raw):
    digits = "".join(c for c in (raw or "") if c.isdigit())
    return digits if 8 <= len(digits) <= 15 else ""


def whatsapp_notification(n):
    """Optional: WhatsApp Cloud API message for important alerts (opt-in, only when WHATSAPP_TOKEN/PHONE_ID are set)."""
    from django.conf import settings

    if not getattr(settings, "WHATSAPP_ENABLED", False) or n.kind not in WA_KINDS:
        return
    user = n.recipient
    phone = clean_phone(user.whatsapp)
    if not phone or not user.is_active or not getattr(user, "whatsapp_alerts", False):
        return
    text = f"{n.actor.full_name} {n.text}"[:300]
    if settings.WHATSAPP_TEMPLATE:
        payload = {"messaging_product": "whatsapp", "to": phone, "type": "template", "template": {
            "name": settings.WHATSAPP_TEMPLATE, "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": text}]}]}}
    else:
        payload = {"messaging_product": "whatsapp", "to": phone, "type": "text", "text": {"body": f"ProNet: {text}\n{(settings.SITE_URL or '') + n.url}"}}
    try:
        import requests

        requests.post(f"https://graph.facebook.com/v20.0/{settings.WHATSAPP_PHONE_ID}/messages", json=payload,
                      headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}"}, timeout=4)
    except Exception:
        pass
