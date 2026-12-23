from django import template
from django.conf import settings
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def adsense_script():
    """AdSense loader, only when ADSENSE_CLIENT is set."""
    if not settings.ADSENSE_CLIENT:
        return ""
    return format_html('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={}" crossorigin="anonymous"></script>', settings.ADSENSE_CLIENT)


@register.simple_tag
def adsense_unit():
    """One responsive ad unit (needs ADSENSE_CLIENT and ADSENSE_SLOT)."""
    if not (settings.ADSENSE_CLIENT and settings.ADSENSE_SLOT):
        return ""
    return format_html(
        '<div class="ad-unit"><span class="ad-label">Ad</span><ins class="adsbygoogle" style="display:block" data-ad-client="{}" data-ad-slot="{}" data-ad-format="auto" data-full-width-responsive="true"></ins><script>(adsbygoogle=window.adsbygoogle||[]).push({{}});</script></div>',
        settings.ADSENSE_CLIENT, settings.ADSENSE_SLOT,
    )
