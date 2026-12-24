"""Numbers for the owner-only 'Creator insights' block on a profile: views, impressions, donation earnings."""
from datetime import timedelta
from decimal import Decimal

from django.db import DatabaseError
from django.db.models import F, Sum
from django.utils import timezone


def _net(qs):
    return qs.aggregate(t=Sum(F("amount") - F("fee")))["t"] or Decimal("0")


def profile_insights(user):
    """Never raises: a missing table just leaves that number at zero."""
    from accounts.models import ProfileView
    from articles.models import Article, ArticleDonation
    from feed.models import PostView

    now = timezone.now()
    d7, d30 = now - timedelta(days=7), now - timedelta(days=30)
    out = {"profile_views_7": 0, "profile_views_30": 0, "profile_viewers_30": 0, "impressions_7": 0, "impressions_30": 0,
           "reach_30": 0, "article_views": 0, "articles": 0, "art_earned": Decimal("0"), "camp_earned": Decimal("0"),
           "art_count": 0, "camp_count": 0}

    def safe(fn):
        try:
            fn()
        except DatabaseError:
            pass

    def views():
        pv = ProfileView.objects.filter(profile=user)
        out["profile_views_7"] = pv.filter(created__gte=d7).count()
        out["profile_views_30"] = pv.filter(created__gte=d30).count()
        out["profile_viewers_30"] = pv.filter(created__gte=d30).values("viewer").distinct().count()

    def imps():
        qs = PostView.objects.filter(post__author=user)
        out["impressions_7"] = qs.filter(created__gte=d7).count()
        m = qs.filter(created__gte=d30)
        out["impressions_30"] = m.count()
        out["reach_30"] = m.values("viewer").distinct().count()

    def arts():
        a = Article.objects.filter(author=user, status="published")
        out["articles"] = a.count()
        out["article_views"] = a.aggregate(v=Sum("views"))["v"] or 0
        paid = ArticleDonation.objects.filter(author=user, status=ArticleDonation.PAID)
        out["art_earned"], out["art_count"] = _net(paid), paid.count()

    def camps():
        from .models import CampaignDonation

        paid = CampaignDonation.objects.filter(campaign__owner=user, status=CampaignDonation.PAID)
        out["camp_earned"], out["camp_count"] = _net(paid), paid.count()

    for fn in (views, imps, arts, camps):
        safe(fn)
    out["earned"] = out["art_earned"] + out["camp_earned"]
    out["supporters"] = out["art_count"] + out["camp_count"]
    return out
