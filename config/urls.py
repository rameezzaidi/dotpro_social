from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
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
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
