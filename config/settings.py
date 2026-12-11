"""Django settings for the Soda Dream project. Secrets come from `.env`."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse_lazy
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in .env (see .env.example).")

DEBUG = env_bool("DJANGO_DEBUG")

ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()
]


INSTALLED_APPS = [
    "unfold",  # must come before django.contrib.admin
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_htmx",
    "django_tailwind_cli",
    "accounts",
    "menu",
    "orders",
    "payments",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "orders.context_processors.cart",
                "accounts.context_processors.rewards",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        # SQLite ignores select_for_update(). IMMEDIATE takes the write lock when a transaction starts, so a
        # second checkout completion waits for the first and then sees the order is already placed.
        "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 20},
    }
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "menu:index"
LOGOUT_REDIRECT_URL = "menu:index"


LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/Chicago"
USE_I18N = True
USE_TZ = True


STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "assets"]

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Tailwind CSS + DaisyUI (django-tailwind-cli). Build output goes to assets/css/tailwind.css.
TAILWIND_CLI_USE_DAISY_UI = True
TAILWIND_CLI_DAISY_UI_SOURCE = "plugin"

# Stripe (test mode). Empty keys are allowed: card payments are then unavailable.
STRIPE_PUBLISHABLE_KEY = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")

# Password for the seed_demo logins.
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "")

# Django admin restyled with django-unfold so it matches the site (prototypes/admin-style.html, variant 2).
UNFOLD = {
    "SITE_TITLE": "Soda Dream back office",
    "SITE_HEADER": "Soda Dream",
    "SITE_SUBHEADER": "Back office",
    "SITE_SYMBOL": "local_drink",
    "SITE_URL": "/",
    # Clicking "Soda Dream" at the top of the sidebar opens these links back to the site.
    "SITE_DROPDOWN": [
        {"icon": "local_drink", "title": "Soda Dream menu", "link": "/"},
        {"icon": "storefront", "title": "Manage pages", "link": reverse_lazy("menu:manage_home")},
        {"icon": "view_kanban", "title": "Live board", "link": reverse_lazy("orders:staff_board")},
        {"icon": "point_of_sale", "title": "New in-store order", "link": reverse_lazy("orders:pos")},
    ],
    "SHOW_VIEW_ON_SITE": False,
    "COLORS": {
        # Tailwind pink, the site's primary color.
        "primary": {
            "50": "oklch(97.1% .014 343.198)",
            "100": "oklch(94.8% .028 342.258)",
            "200": "oklch(89.9% .061 343.231)",
            "300": "oklch(82.3% .12 346.018)",
            "400": "oklch(71.8% .202 349.761)",
            "500": "oklch(65.6% .241 354.308)",
            "600": "oklch(59.2% .249 .584)",
            "700": "oklch(52.5% .223 3.958)",
            "800": "oklch(45.9% .187 3.815)",
            "900": "oklch(40.8% .153 2.432)",
            "950": "oklch(28.4% .109 3.907)",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": "Back to Soda Dream",
                "items": [
                    {"title": "Soda Dream menu", "icon": "arrow_back", "link": "/"},
                    {"title": "Manage pages", "icon": "storefront", "link": reverse_lazy("menu:manage_home")},
                    {"title": "Live board", "icon": "view_kanban", "link": reverse_lazy("orders:staff_board")},
                ],
            },
            {
                "title": "Menu setup",
                "separator": True,
                "items": [
                    {
                        "title": "Menu items",
                        "icon": "local_cafe",
                        "link": reverse_lazy("admin:menu_menuitem_changelist"),
                    },
                    {
                        "title": "Menu categories",
                        "icon": "category",
                        "link": reverse_lazy("admin:menu_menucategory_changelist"),
                    },
                    {"title": "Sizes", "icon": "straighten", "link": reverse_lazy("admin:menu_size_changelist")},
                    {
                        "title": "Add-in categories",
                        "icon": "tune",
                        "link": reverse_lazy("admin:menu_addincategory_changelist"),
                    },
                    {"title": "Add-ins", "icon": "add_circle", "link": reverse_lazy("admin:menu_addin_changelist")},
                    {
                        "title": "Reward items",
                        "icon": "redeem",
                        "link": reverse_lazy("admin:menu_rewarditem_changelist"),
                    },
                ],
            },
            {
                "title": "Shop",
                "separator": True,
                "items": [
                    {
                        "title": "Store hours",
                        "icon": "schedule",
                        "link": reverse_lazy("admin:orders_storehours_changelist"),
                    },
                    {
                        "title": "Slot overrides",
                        "icon": "event_busy",
                        "link": reverse_lazy("admin:orders_slotoverride_changelist"),
                    },
                    {
                        "title": "Store settings",
                        "icon": "settings",
                        "link": reverse_lazy("admin:orders_storesettings_changelist"),
                    },
                ],
            },
            {
                "title": "People",
                "separator": True,
                "items": [
                    {
                        "title": "Users and roles",
                        "icon": "badge",
                        "link": reverse_lazy("admin:accounts_user_changelist"),
                    },
                    {
                        "title": "Rewards accounts",
                        "icon": "loyalty",
                        "link": reverse_lazy("admin:accounts_rewardsaccount_changelist"),
                    },
                ],
            },
        ],
    },
}
