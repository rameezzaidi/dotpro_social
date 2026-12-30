from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from django.http import HttpResponse as _HttpResponse


def _ads_txt(request):
    from django.conf import settings as _s

    pub = _s.ADSENSE_CLIENT.replace("ca-", "") if _s.ADSENSE_CLIENT else ""
    return _HttpResponse(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n" if pub else "", content_type="text/plain")


urlpatterns = [
    path("ads.txt", _ads_txt),
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
    path("", include("feed.urls")),
    path("", include("accounts.urls")),
    path("network/", include("network.urls")),
    path("messages/", include("chat.urls")),
    path("notifications/", include("notifications.urls")),
    path("careers/", include("careers.urls")),
    path("", include("community.urls")),
    path("", include("verification.urls")),
    path("", include("moderation.urls")),
    path("proof/", include("proof.urls")),
    path("collab/", include("collab.urls")),
    path("creator/", include("creator.urls")),
    path("ai/", include("ai.urls")),
    path("growth/", include("growth.urls")),
    path("trust/", include("trust.urls")),
    path("hire/", include("hire.urls")),
    path("mentors/", include("mentor.urls")),
    path("work/", include("blue.urls")),
    path("articles/", include("articles.urls")),
    path("live/", include("live.urls")),
    path("", include("leadgen.urls")),
    path("ads/", include("ads.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
