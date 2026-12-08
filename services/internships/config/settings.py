"""Django settings for the STAGELINK internships service."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default=env("SECRET_KEY", default="django-insecure-internships-development-key"),
)
DEBUG = env.bool("DJANGO_DEBUG", default=env.bool("DEBUG", default=False))
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"]),
)
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "internships",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DB_ENGINE = env("DB_ENGINE", default="django.db.backends.sqlite3")

if DB_ENGINE.endswith("sqlite3"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": env("DB_NAME", default=str(BASE_DIR / "db.sqlite3")),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": DB_ENGINE,
            "NAME": env("DB_NAME", default="internships"),
            "USER": env("DB_USER", default="stagelink"),
            "PASSWORD": env("DB_PASSWORD", default="stagelink"),
            "HOST": env("DB_HOST", default="localhost"),
            "PORT": env("DB_PORT", default="5432"),
            "CONN_MAX_AGE": env.int("DATABASE_CONN_MAX_AGE", default=60),
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Uploaded student submissions. These files must never be served directly:
# every download goes through the authorised endpoint. The directory may live on
# a mounted volume in Docker; see docs/media-storage.md.
MEDIA_ROOT = env("MEDIA_ROOT", default=str(BASE_DIR / "media"))
MEDIA_URL = "/media/"
MAX_SUBMISSION_SIZE_BYTES = env.int(
    "MAX_SUBMISSION_SIZE_BYTES", default=10 * 1024 * 1024
)
ALLOWED_SUBMISSION_EXTENSIONS = (
    ".pdf",
    ".docx",
    ".pptx",
    ".jpg",
    ".jpeg",
    ".png",
    ".csv",
)
ALLOWED_SUBMISSION_CONTENT_TYPES = (
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "image/jpeg",
    "image/png",
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
)
# Never make uploaded files world-readable on disk.
FILE_UPLOAD_PERMISSIONS = 0o640
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o750

# WhiteNoise serves the admin and DRF static assets from STATIC_ROOT when the
# services run under gunicorn (runserver handles them itself in DEBUG).
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Shared secret for service-to-service calls (X-Service-Token header).
# Empty by default, so if it is not configured, nothing passes.
INTERNAL_SERVICE_TOKEN = env("INTERNAL_SERVICE_TOKEN", default="")

# Identity & Profiles internal directory, used to verify supervisors before
# assignment and to resolve university-administrator notification recipients.
IDENTITY_BASE_URL = env("IDENTITY_BASE_URL", default="http://localhost:8001")
IDENTITY_TIMEOUT_SECONDS = env.float("IDENTITY_TIMEOUT_SECONDS", default=5.0)
IDENTITY_DIRECTORY_CACHE_SECONDS = env.int(
    "IDENTITY_DIRECTORY_CACHE_SECONDS", default=60
)
IDENTITY_DIRECTORY_ERROR_CACHE_SECONDS = env.int(
    "IDENTITY_DIRECTORY_ERROR_CACHE_SECONDS", default=10
)

# Notifications service. Calls are best-effort: a failure never rolls back the
# internship change. Delivery happens after the database commit.
NOTIFICATIONS_BASE_URL = env(
    "NOTIFICATIONS_BASE_URL", default="http://localhost:8005"
)
NOTIFICATIONS_TIMEOUT_SECONDS = env.float(
    "NOTIFICATIONS_TIMEOUT_SECONDS", default=5.0
)
NOTIFICATIONS_ENABLED = env.bool("NOTIFICATIONS_ENABLED", default=True)

# Transport used to hand notification events to the Notifications service
# (ADR-011). Compose sets "amqp"; "http" is the standalone/unit-test fallback.
NOTIFICATIONS_TRANSPORT = env("NOTIFICATIONS_TRANSPORT", default="http")
RABBITMQ_URL = env(
    "RABBITMQ_URL",
    default="amqp://stagelink:stagelink@localhost:5672/%2F",
)
EVENT_EXCHANGE = env("EVENT_EXCHANGE", default="stagelink.events")

# Applications service, used to release a reserved place after an approved
# cancellation. The call is retried by the release_cancelled_places command.
APPLICATIONS_BASE_URL = env(
    "APPLICATIONS_BASE_URL", default="http://localhost:8003"
)
APPLICATIONS_TIMEOUT_SECONDS = env.float(
    "APPLICATIONS_TIMEOUT_SECONDS", default=5.0
)

# JWT issued by the Identity & Profiles service. The signing key must match theirs.
# The algorithm is fixed in code on purpose, not read from the environment, so it
# cannot be weakened by configuration.
JWT_SIGNING_KEY = env("JWT_SIGNING_KEY", default=SECRET_KEY)
JWT_ALGORITHM = "HS256"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "internships.authentication.IdentityJWTAuthentication",
    ],
    # Secure default: every endpoint requires an authenticated caller unless it
    # explicitly opts out.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    # Every error uses the shared {code, message, details} envelope.
    "EXCEPTION_HANDLER": "internships.exceptions.service_exception_handler",
}

# Transport security. Defaults are safe for local development; a deployment sets
# SECURE_SSL_REDIRECT and SECURE_HSTS_SECONDS explicitly.
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=not DEBUG)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = SECURE_HSTS_SECONDS > 0
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Set only when running behind a TLS-terminating proxy that overwrites the header.
if env.bool("SECURE_PROXY_SSL_HEADER", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Browser clients call the APIs from a different origin. Only explicitly
# allowed origins are accepted; authentication uses the Bearer header, not
# cookies, so credentials are not shared.
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = False
