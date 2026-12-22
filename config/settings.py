"""Django settings for the fuel-aware routing API."""

from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-only-assessment-key-change-in-production",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "rest_framework",
    "routing.apps.RoutingConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# OSM tile servers require a Referer. Django's default same-origin policy
# strips it on cross-origin tile requests and the map tiles return 403.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "fuel-route-cache",
        "TIMEOUT": 60 * 60 * 12,
    }
}

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "UNAUTHENTICATED_USER": None,
}

# Vehicle and planning constants.
VEHICLE_RANGE_MILES = 500.0
VEHICLE_MPG = 10.0
VEHICLE_TANK_GALLONS = VEHICLE_RANGE_MILES / VEHICLE_MPG
ROUTE_CORRIDOR_MILES = 10.0
STARTING_TANK_ASSUMPTION = (
    "The vehicle starts with a full 50-gallon tank (500 miles of range). "
    "total_money_spent is the cost of fuel purchased at recommended stops "
    "along the route and does not include the initial fill-up."
)

# External services. No API keys are required.
OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")
NOMINATIM_BASE_URL = os.environ.get(
    "NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org"
)
HTTP_USER_AGENT = os.environ.get(
    "HTTP_USER_AGENT",
    "FuelRouteAssessment/1.0 (django-assessment; contact=local)",
)
HTTP_TIMEOUT_SECONDS = 20

DATA_DIR = BASE_DIR / "data"
STATIONS_PATH = DATA_DIR / "stations.json"
US_PLACES_PATH = DATA_DIR / "us_places.json.gz"
US_STATES_PATH = DATA_DIR / "us_states.geojson"
FUEL_CSV_PATH = DATA_DIR / "fuel-prices-for-be-assessment.csv"
