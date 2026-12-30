import os
from pathlib import Path
from urllib.parse import urlparse, unquote

BASE_DIR = Path(__file__).resolve().parent.parent

ON_VERCEL = bool(os.environ.get("VERCEL"))

SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY:
    if os.environ.get("DATABASE_URL"):
        # Production without SECRET_KEY: derive a stable, private key from the database URL instead of using a public default.
        import hashlib

        SECRET_KEY = hashlib.sha256(("pronet-derived-key:" + os.environ["DATABASE_URL"]).encode()).hexdigest()
    else:
        SECRET_KEY = "dev-insecure-change-me-in-production"   # local development only
# Local: DEBUG default 1. Vercel: DEBUG default 0 (set DEBUG=1 there only to see errors while testing).
DEBUG = os.environ.get("DEBUG", "0" if ON_VERCEL else "1") == "1"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", ".vercel.app" if ON_VERCEL else "*").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
if ON_VERCEL:
    # Vercel's own deployment URLs are trusted automatically (custom domains go in CSRF_TRUSTED_ORIGINS).
    for _k in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        _h = os.environ.get(_k)
        if _h and "https://" + _h not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append("https://" + _h)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "network",
    "feed",
    "notifications",
    "chat",
    "careers",
    "proof",
    "collab",
    "creator",
    "ai",
    "community",
    "verification",
    "moderation",
    "growth",
    "trust",
    "hire",
    "mentor",
    "blue",
    "articles",
    "live",
    "leadgen",
    "ads",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.UserPreferencesMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "moderation.middleware.ModerationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

try:  # WhiteNoise serves static files on Vercel; optional locally (pip install -r requirements.txt)
    import whitenoise  # noqa: F401
except ImportError:
    MIDDLEWARE.remove("whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "notifications.context.counters",
                "chat.context.counters",
                "moderation.context.moderation",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


def _database_from_url(url):
    u = urlparse(url)
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": u.path.lstrip("/"),
        "USER": unquote(u.username or ""),
        "PASSWORD": unquote(u.password or ""),
        "HOST": u.hostname or "",
        "PORT": u.port or "",
        "CONN_MAX_AGE": 60,
        "OPTIONS": {"sslmode": "require"} if "sslmode=require" in (u.query or "") else {},
    }


if os.environ.get("DATABASE_URL"):
    DATABASES = {"default": _database_from_url(os.environ["DATABASE_URL"])}
elif os.environ.get("DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["DB_NAME"],
            "USER": os.environ.get("DB_USER", "postgres"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }
else:
    # Default: SQLite, taake bina setup ke foran chal jaye
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "feed:home"
LOGOUT_REDIRECT_URL = "accounts:login"

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ur", "اردو"), ("ar", "العربية"), ("hi", "हिन्दी")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = os.environ.get("TIME_ZONE", "Asia/Karachi")
USE_I18N = True
USE_TZ = True


STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Private (never web-served) storage for identity verification files
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"
if ON_VERCEL:
    # Vercel's disk is read-only except /tmp (and /tmp is wiped). Real uploads need S3_* below.
    MEDIA_ROOT = Path("/tmp/media")
    PRIVATE_MEDIA_ROOT = Path("/tmp/private_media")

# WhiteNoise: static files straight from the app (no collectstatic step needed on Vercel).
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = DEBUG

# ---- S3-compatible file storage (Cloudflare R2, Supabase Storage, AWS S3, Backblaze B2...) ----
# Needed on Vercel so avatars, post images, article images and verification files survive.
S3_BUCKET = os.environ.get("S3_BUCKET", "")
S3_ENABLED = bool(S3_BUCKET and os.environ.get("S3_ACCESS_KEY_ID") and os.environ.get("S3_SECRET_ACCESS_KEY"))
S3_PUBLIC_URL = os.environ.get("S3_PUBLIC_URL", "").rstrip("/")   # public base URL of the bucket (r2.dev / custom domain)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage" if "whitenoise.middleware.WhiteNoiseMiddleware" in MIDDLEWARE
                    else "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
if S3_ENABLED:
    _s3 = {
        "bucket_name": S3_BUCKET,
        "access_key": os.environ["S3_ACCESS_KEY_ID"],
        "secret_key": os.environ["S3_SECRET_ACCESS_KEY"],
        "endpoint_url": os.environ.get("S3_ENDPOINT_URL") or None,
        "region_name": os.environ.get("S3_REGION", "auto"),
        "signature_version": "s3v4",
        "addressing_style": os.environ.get("S3_ADDRESSING_STYLE", "path"),   # Neon/R2/MinIO: path; AWS: virtual
        "file_overwrite": False,
        "querystring_auth": False,
        "default_acl": None,
    }
    _pub = {**_s3, "location": "media"}
    if S3_PUBLIC_URL:
        _pub["custom_domain"] = S3_PUBLIC_URL.split("://", 1)[-1]   # public files are linked via the bucket's public URL
        MEDIA_URL = S3_PUBLIC_URL + "/media/"
    STORAGES["default"] = {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": _pub}
    # Private bucket prefix for identity files: signed, never public.
    # Use a separate PRIVATE bucket (S3_PRIVATE_BUCKET); the public bucket must never hold ID documents.
    PRIVATE_S3_OPTIONS = {**_s3, "bucket_name": os.environ.get("S3_PRIVATE_BUCKET") or S3_BUCKET,
                          "location": "private", "querystring_auth": True}
VERIFICATION_PURGE_FILES = os.environ.get("VERIFICATION_PURGE_FILES", "1") == "1"
VERIFICATION_ID_PEPPER = os.environ.get("VERIFICATION_ID_PEPPER", SECRET_KEY)
DATA_UPLOAD_MAX_MEMORY_SIZE = 40 * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DATA_UPLOAD_MAX_MEMORY_SIZE = 8 * 1024 * 1024
MAX_IMAGE_MB = 5

if not DEBUG:
    SESSION_COOKIE_SECURE = os.environ.get("SECURE_COOKIES", "1") == "1"
    CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE


# --- Phase 3 ---
PLATFORM_FEE_PERCENT = int(os.environ.get("PLATFORM_FEE_PERCENT", "10"))
HIRE_FEE_PERCENT = int(os.environ.get("HIRE_FEE_PERCENT", "8"))          # taken from the freelancer on each released milestone
TALENT_UNLOCK_PRICE = int(os.environ.get("TALENT_UNLOCK_PRICE", "200"))   # PKR per unlocked candidate
RESULT_FEE_PERCENT = int(os.environ.get("RESULT_FEE_PERCENT", "8"))       # Pay-per-Result: % of the first monthly salary, escrowed and charged only if the hire sticks
MENTOR_FEE_PERCENT = int(os.environ.get("MENTOR_FEE_PERCENT", "10"))      # taken from the mentor when a session is completed
# WhatsApp Cloud API (optional). Without these the bot still parses messages but cannot send replies.
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_ID = os.environ.get("WHATSAPP_PHONE_ID", "")
WHATSAPP_APP_SECRET = os.environ.get("WHATSAPP_APP_SECRET", "")
MIN_PAYOUT = int(os.environ.get("MIN_PAYOUT", "500"))
AI_DAILY_LIMIT = int(os.environ.get("AI_DAILY_LIMIT", "30"))


# ---- Moderation (reports, blocks, suspensions, appeals) ----
MODERATION_AUTOHIDE_WEIGHT = float(os.environ.get("MODERATION_AUTOHIDE_WEIGHT", "3.0"))  # sum of reporter weights that hides a post for review
MODERATION_MAX_REPORTS_PER_DAY = 15
MODERATION_APPEAL_MAX = 2                    # appeals allowed per decision
MODERATION_APPEAL_COOLDOWN_HOURS = 24        # wait before a second appeal
MODERATION_FOUR_EYES = os.environ.get("MODERATION_FOUR_EYES", "1") == "1"  # an appeal is judged by someone other than the moderator who decided
MODERATION_EVIDENCE_MAX_MB = 5

# ---- Messaging ----
MESSAGE_REQUEST_LIMIT = 1          # messages a stranger may send before the recipient accepts
CHAT_MAX_FILE_MB = int(os.environ.get("CHAT_MAX_FILE_MB", "4"))   # chat attachment limit (Vercel accepts about 4.5 MB per request)
AUTO_REPLY_COOLDOWN_HOURS = 24     # one auto-reply per conversation per this many hours

# ---- Growth ----
BOOST_FREE_PER_MONTH = 3           # free boosts every user gets each calendar month
CV_BOOST_FREE_PER_MONTH = 1        # free CV boosts each member gets every calendar month
CV_BOOST_DAYS = 7                  # how long one CV boost lasts
CV_BOOST_PRICE = float(os.environ.get("CV_BOOST_PRICE", "2"))   # extra boosts cost this much from the wallet (wallet currency units)
BOOST_HOURS = 48                   # how long one boost lasts
BOOST_MAX_POST_AGE_DAYS = 7        # only fairly fresh posts can be boosted
TEST_QUESTIONS = 10                # questions drawn at random from the bank for one live test
TEST_MAX_SWITCHES = 3              # leaving the test tab this many times ends the attempt

# ---- Trust ----
TRUST_MIN_CONFIRMATIONS = 2        # colleagues needed to mark an experience as verified
TRUST_MIN_OVERLAP_DAYS = 30        # a colleague must have overlapped at least this long
INTERVIEW_DAILY_SESSIONS = 5
GAP_DAILY_REPORTS = 10

# Post attachments (feed.media)
MAX_POST_FILES = 8
MAX_VIDEO_MB = 200
MAX_REEL_MB = 100
MAX_REEL_SECONDS = 90
VIDEO_PROCESS_ASYNC = not ON_VERCEL   # convert/poster in a background thread (needs ffmpeg on the server)
MAX_DOC_MB = 25


# ---- Phase 27: email, Google sign-in, AdSense (all optional, switched on by environment variables) ----
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")  # e.g. https://dotprosocial.vercel.app (used in emails)
if os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") != "0"
    EMAIL_TIMEOUT = 8
    EMAIL_ENABLED = True
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"  # prints emails in the terminal (local development)
    EMAIL_ENABLED = False
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "ProNet <no-reply@pronet.local>")
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
ADSENSE_CLIENT = os.environ.get("ADSENSE_CLIENT", "")  # e.g. ca-pub-1234567890123456
ADSENSE_SLOT = os.environ.get("ADSENSE_SLOT", "")


# ---- Phase 28: payments, WhatsApp alerts (all optional, switched on by environment variables) ----
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
PAYMENT_CURRENCY = os.environ.get("PAYMENT_CURRENCY", "usd").strip().strip("\"'").strip().lower() or "usd"
# Manual methods (EasyPaisa / JazzCash / bank): shown to the user, admin approves the proof. One line per method.
MANUAL_PAY_DETAILS = os.environ.get("MANUAL_PAY_DETAILS", "")  # e.g. "EasyPaisa: 0331-2191682 (DotPro Innovation)|JazzCash: 03xx..."
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")          # Meta WhatsApp Cloud API permanent token
WHATSAPP_PHONE_ID = os.environ.get("WHATSAPP_PHONE_ID", "")
WHATSAPP_TEMPLATE = os.environ.get("WHATSAPP_TEMPLATE", "")    # approved template with one {{1}} body variable (needed to message people first)
WHATSAPP_TEMPLATE_LANG = os.environ.get("WHATSAPP_TEMPLATE_LANG", "en")
WHATSAPP_ENABLED = bool(WHATSAPP_TOKEN and WHATSAPP_PHONE_ID)
MAX_STORY_VIDEO_MB = 4  # Vercel request limit is 4.5 MB

MIN_DONATION = int(os.environ.get("MIN_DONATION") or ("500" if PAYMENT_CURRENCY == "pkr" else "5"))  # smallest article donation (in PAYMENT_CURRENCY units)
ADS_CPM = float(os.environ.get("ADS_CPM") or ("300" if PAYMENT_CURRENCY == "pkr" else "2"))   # price per 1000 ad impressions (wallet currency units)
ADS_MIN_BUDGET = float(os.environ.get("ADS_MIN_BUDGET") or ("500" if PAYMENT_CURRENCY == "pkr" else "5"))
ADS_MAX_BUDGET = float(os.environ.get("ADS_MAX_BUDGET") or ("1000000" if PAYMENT_CURRENCY == "pkr" else "10000"))

# Own WebRTC live rooms (no third-party video service). Media goes browser-to-browser; Django only carries the signalling.
LIVE_MAX_PARTICIPANTS = int(os.environ.get("LIVE_MAX_PARTICIPANTS") or 8)   # people inside one room (host included)
LIVE_MAX_SPEAKERS = int(os.environ.get("LIVE_MAX_SPEAKERS") or 4)           # host + approved speakers who send video/audio
# STUN finds the public address; TURN relays when a network blocks direct connections. Self-host coturn for both (see LIVE_OWN_SERVER.md).
LIVE_STUN_URLS = [u.strip() for u in os.environ.get("LIVE_STUN_URLS", "stun:stun.l.google.com:19302").split(",") if u.strip()]
LIVE_TURN_URLS = [u.strip() for u in os.environ.get("LIVE_TURN_URLS", "").split(",") if u.strip()]   # e.g. turn:turn.yourdomain.com:3478,turns:turn.yourdomain.com:5349
LIVE_TURN_SECRET = os.environ.get("LIVE_TURN_SECRET", "")                    # coturn static-auth-secret; short-lived logins are made from it
