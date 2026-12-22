"""Autocomplete sources: skills (built-in list + what members use) and companies / universities with their logo.

Logos are looked up online on Wikidata (official logo image, else the organisation's website favicon).
Everything fails soft: with no internet you still get names already used on ProNet and a letter avatar."""
import json
import logging
import re
import urllib.parse
import urllib.request
from urllib.parse import urlparse

from django.core.cache import cache
from django.db.models import Count

from .cities_list import CITIES
from .skills_list import SKILLS

log = logging.getLogger(__name__)

UA = "ProNet/1.0 (profile autocomplete; contact: admin@localhost)"
WD_API = "https://www.wikidata.org/w/api.php"
TIMEOUT = 4
CACHE_SECONDS = 60 * 60 * 24

# Hosts a stored logo may come from (everything else is dropped when a form is saved).
ALLOWED_LOGO_HOSTS = {"commons.wikimedia.org", "upload.wikimedia.org", "www.google.com", "icons.duckduckgo.com"}
SCHOOL_WORDS = ("universit", "college", "school", "institute", "academy", "polytechnic", "madrasa", "campus", "iba", "nust", "fast", "comsats")


def is_allowed_logo(url):
    if not url or len(url) > 400:
        return False
    p = urlparse(url)
    if p.scheme != "https" or p.hostname not in ALLOWED_LOGO_HOSTS:
        return False
    if p.hostname == "www.google.com" and not p.path.startswith("/s2/favicons"):
        return False
    return True


# ------------------------------------------------------------------ skills
def skill_suggestions(q, user, limit=8, include_have=False):
    from .models import Skill

    q = " ".join((q or "").split())
    have = set() if include_have else {s.lower() for s in Skill.objects.filter(user=user).values_list("name", flat=True)}
    ql = q.lower()
    popular = list(Skill.objects.values("name").annotate(n=Count("user")).order_by("-n")[:400])
    pool, seen = [], set()
    for name in [p["name"] for p in popular] + SKILLS:
        k = name.lower()
        if k in seen:
            continue
        seen.add(k)
        pool.append(name)
    if not ql:
        out = [n for n in pool if n.lower() not in have]
        return [{"name": n} for n in out[:limit]]

    def rank(n):
        k = n.lower()
        if k == ql:
            return 0
        if k.startswith(ql):
            return 1
        if any(w.startswith(ql) for w in re.split(r"[\s./+-]+", k)):
            return 2
        return 3 if ql in k else 9

    cands = sorted((n for n in pool if n.lower() not in have and rank(n) < 9), key=lambda n: (rank(n), len(n), n.lower()))
    strong = [n for n in cands if rank(n) <= 2]
    hits = strong if len(strong) >= 4 else cands  # loose "contains" matches only fill in when there are few good ones
    return [{"name": n} for n in hits[:limit]]


# ------------------------------------------------------------------ organisations (Wikidata)
def _get_json(params):
    url = WD_API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 (fixed https host)
        return json.loads(r.read().decode("utf-8"))


def _claim(entity, prop):
    for c in (entity.get("claims") or {}).get(prop, []):
        v = (c.get("mainsnak") or {}).get("datavalue", {}).get("value")
        if v:
            return v
    return None


def logo_from_entity(entity):
    """Official logo (P154), else the web favicon of the official website (P856), else the main image (P18)."""
    img = _claim(entity, "P154")
    if isinstance(img, str):
        return "https://commons.wikimedia.org/wiki/Special:FilePath/%s?width=128" % urllib.parse.quote(img.replace(" ", "_"))
    site = _claim(entity, "P856")
    if isinstance(site, str):
        host = urlparse(site).hostname
        if host:
            return "https://www.google.com/s2/favicons?domain=%s&sz=128" % host
    img = _claim(entity, "P18")
    if isinstance(img, str):
        return "https://commons.wikimedia.org/wiki/Special:FilePath/%s?width=128" % urllib.parse.quote(img.replace(" ", "_"))
    return ""


def _wikidata(kind, q):
    found = _get_json({"action": "wbsearchentities", "search": q, "language": "en", "uselang": "en", "type": "item", "limit": 10, "format": "json"}).get("search", [])
    rows = []
    for f in found:
        text = ((f.get("description") or "") + " " + (f.get("label") or "")).lower()
        is_school = any(w in text for w in SCHOOL_WORDS)
        if kind == "school" and not is_school:
            continue
        if kind == "company" and is_school and "company" not in text:
            continue
        rows.append(f)
    rows = rows[:6]
    if not rows:
        return []
    ents = _get_json({"action": "wbgetentities", "ids": "|".join(r["id"] for r in rows), "props": "claims", "format": "json"}).get("entities", {})
    out = []
    for r in rows:
        out.append({"name": r.get("label") or r["id"], "sub": r.get("description") or "", "logo": logo_from_entity(ents.get(r["id"], {})), "source": "web"})
    return out


def _local(kind, q, limit=5):
    """Names other members already used (works offline, and covers small local companies)."""
    from .models import Education, Experience

    if kind == "company":
        qs = Experience.objects.filter(company__icontains=q).values("company", "logo_url")
        key = "company"
    else:
        qs = Education.objects.filter(school__icontains=q).values("school", "logo_url")
        key = "school"
    out, seen = [], set()
    for row in qs.order_by("-logo_url")[:80]:
        name = row[key].strip()
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name, "sub": "", "logo": row["logo_url"] if is_allowed_logo(row["logo_url"]) else "", "source": "members"})
        if len(out) >= limit:
            break
    return out


def org_suggestions(kind, q):
    q = " ".join((q or "").split())
    if len(q) < 2:
        return []
    local = _local(kind, q)
    ck = "orgsug:%s:%s" % (kind, q.lower())
    web = cache.get(ck)
    if web is None:
        try:
            web = _wikidata(kind, q)
        except Exception as exc:  # network down, blocked, rate limited ...
            log.info("logo lookup failed: %s", exc)
            return local
        cache.set(ck, web, CACHE_SECONDS)
    out, seen = [], set()
    # a member-used name that already has a logo goes first, then the web results
    for item in sorted(local, key=lambda i: not i["logo"]) + web:
        k = item["name"].lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(item)
    # members' entries without a logo borrow it from a web result with the same name
    return out[:8]


# ------------------------------------------------------------------ cities
def _city_rank(name, ql):
    k = name.lower()
    city = k.split(",")[0]
    if city == ql:
        return 0
    if city.startswith(ql):
        return 1
    if any(w.startswith(ql) for w in re.split(r"[\s-]+", k)):
        return 2
    return 3 if ql in k else 9


def _wikidata_cities(q):
    found = _get_json({"action": "wbsearchentities", "search": q, "language": "en", "uselang": "en", "type": "item", "limit": 8, "format": "json"}).get("search", [])
    out = []
    for f in found:
        d = (f.get("description") or "")
        dl = d.lower()
        if not any(w in dl for w in ("city", "town", "municipality", "capital", "village")):
            continue
        country = d.split(",")[-1].strip() if "," in d else ""
        label = f.get("label") or ""
        if label:
            out.append("%s, %s" % (label, country) if country else label)
    return out


def city_suggestions(q, limit=8):
    """Built-in cities + places members already used; unknown towns are looked up online (soft fail)."""
    from careers.models import Company, Job
    from .models import Experience, User

    q = " ".join((q or "").split())
    ql = q.lower()
    if not ql:
        return [{"name": n} for n in CITIES[:limit]]
    used = []
    for model in (User, Experience, Job, Company):
        used += list(model.objects.filter(location__icontains=q).exclude(location="").values_list("location", flat=True)[:30])
    pool, seen = [], set()
    for n in CITIES + [u.strip() for u in used if u and len(u) < 80]:
        k = n.lower()
        if k not in seen:
            seen.add(k)
            pool.append(n)
    hits = sorted((n for n in pool if _city_rank(n, ql) < 9), key=lambda n: (_city_rank(n, ql), len(n), n.lower()))[:limit]
    if len(hits) < 3 and len(ql) >= 3:
        key = "city:" + ql
        extra = cache.get(key)
        if extra is None:
            try:
                extra = _wikidata_cities(q)
            except Exception as e:  # noqa: BLE001 - offline is fine
                log.info("city lookup failed: %s", e)
                extra = []
            cache.set(key, extra, CACHE_SECONDS if extra else 600)
        for n in extra:
            if n.lower() not in {h.lower() for h in hits}:
                hits.append(n)
    return [{"name": n} for n in hits[:limit]]
