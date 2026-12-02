import os
from pathlib import Path

# PyMySQL stands in for mysqlclient (no C compiler needed on Windows).
# Needs:  pip install pymysql cryptography
import pymysql
pymysql.version_info = (2, 2, 1, "final", 0)
pymysql.install_as_MySQLdb()

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key")
DEBUG = os.environ.get("DJANGO_DEBUG", "True") == "True"
ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "djangoapp",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "djangoapp.middleware.IDCardRequiredMiddleware",   # forces every user to upload an ID card
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "lab_booking.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,   # finds djangoapp/templates/
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "djangoapp.context_processors.user_profile",
            ],
        },
    },
]

WSGI_APPLICATION = "lab_booking.wsgi.application"

# MySQL is the default. Set USE_SQLITE=1 in the terminal only for the one-time
# dumpdata of your old SQLite data.
if os.environ.get("USE_SQLITE") == "1":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("DB_NAME", "lab_booking"),
            "USER": os.environ.get("DB_USER", "lab_user"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("DB_PORT", "3306"),
            "OPTIONS": {
                "charset": "utf8mb4",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            },
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# ID card photos are stored here, NOT under MEDIA_ROOT/MEDIA_URL, and are only
# served through the permission-checked `id_card_file` view.
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- Authentication ----
LOGIN_URL = "login"
LOGOUT_REDIRECT_URL = "login"

# Own cookie names so this project never clashes with other Django projects on 127.0.0.1
CSRF_COOKIE_NAME = "labsite_csrftoken"
SESSION_COOKIE_NAME = "labsite_sessionid"

# ---- Sessions ----
# Session data (the login itself, saved booking drafts) lives in the database table django_session;
# the browser only holds the session ID in the cookie named above.
SESSION_COOKIE_AGE = 60 * 60            # logged out after 1 hour with no activity (seconds)
SESSION_SAVE_EVERY_REQUEST = True       # every page visit pushes that 1 hour forward
SESSION_EXPIRE_AT_BROWSER_CLOSE = True  # closing the browser also ends the login
SESSION_COOKIE_HTTPONLY = True          # JavaScript cannot read the session ID (Django default, kept explicit)
SESSION_COOKIE_SAMESITE = "Lax"
# When the site is served over HTTPS, also set:  SESSION_COOKIE_SECURE = True  and  CSRF_COOKIE_SECURE = True

# Password-reset emails are printed in the terminal during development.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "Lab Booking <noreply@labbooking.local>"
LOGIN_REDIRECT_URL = "lab_book"
