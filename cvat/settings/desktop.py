# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

"""
Settings for the standalone single-user desktop application.

All services are private to the current OS user: the database is an SQLite file,
Redis is only reachable through a Unix socket, and the HTTP server listens on the loopback interface.
"""

import os
from pathlib import Path


def _default_data_dir() -> Path:
    # https://specifications.freedesktop.org/basedir-spec/latest/
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(data_home, "cvat-desktop")


# The base settings derive every storage directory from this variable
os.environ.setdefault("CVAT_BASE_DIR", str(_default_data_dir()))
Path(os.environ["CVAT_BASE_DIR"]).mkdir(mode=0o700, parents=True, exist_ok=True)

# Inherit parent config
from .base import *  # pylint: disable=wildcard-import

DEBUG = False

IAM_SINGLE_USER = True
DESKTOP_USERNAME = "local_user"

# Authorizes the desktop window to open a session. The rundesktop command generates it.
DESKTOP_LAUNCH_TOKEN = None
DESKTOP_UI_ROOT = Path(
    os.environ.get("CVAT_DESKTOP_UI_ROOT", Path(__file__).parents[2] / "cvat-ui/dist")
)

ALLOWED_HOSTS = ["127.0.0.1"]
ROOT_URLCONF = "cvat.apps.desktop.urls"

INSTALLED_APPS += ["cvat.apps.desktop"]
# Its disk and memory usage thresholds are meant for server monitoring.
# The UI refuses to start when they are exceeded.
INSTALLED_APPS.remove("health_check.contrib.psutil")

# The remaining authentication methods are only useful for remote clients
REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] = [
    "rest_framework.authentication.SessionAuthentication",
]
SESSION_COOKIE_AGE = 10 * 365 * 24 * 3600

# There is no reverse proxy
USE_X_FORWARDED_HOST = False
SECURE_PROXY_SSL_HEADER = None
SMOKESCREEN_ENABLED = False

# InternalRedirectMiddleware serves the files that nginx serves in the server deployment
SENDFILE_BACKEND = "django_sendfile.backends.nginx"
SENDFILE_URL = "/"
# File fields contain paths inside the data directory. The default value is the working directory.
MEDIA_ROOT = BASE_DIR
# Must be the outermost one, so that other middleware does not process the file contents
MIDDLEWARE.insert(0, "cvat.apps.desktop.middleware.InternalRedirectMiddleware")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            # Several processes use the database. A deferred transaction fails immediately,
            # ignoring the timeout, if it starts writing after another process has written.
            # https://docs.djangoproject.com/en/5.2/ref/databases/#sqlite-transaction-behavior
            "transaction_mode": "IMMEDIATE",
            "timeout": 60,
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
        },
    },
}

# LibreYOLO weights (*.pt) from this directory are offered for automatic annotation
DESKTOP_MODELS_ROOT = BASE_DIR / "models"
DESKTOP_MODELS_ROOT.mkdir(mode=0o700, exist_ok=True)
LAMBDA_GATEWAY_CLASS = "cvat.apps.desktop.libreyolo_gateway.DesktopLambdaGateway"

RUNTIME_ROOT = BASE_DIR / "run"
RUNTIME_ROOT.mkdir(mode=0o700, exist_ok=True)
REDIS_ROOT = BASE_DIR / "redis"
REDIS_ROOT.mkdir(mode=0o700, exist_ok=True)
REDIS_SOCKET = RUNTIME_ROOT / "redis.sock"

REDIS_INMEM_SETTINGS = {
    "UNIX_SOCKET_PATH": str(REDIS_SOCKET),
    "DB": REDIS_INMEM_DATABASES.RQ,
}
for _queue_settings in RQ_QUEUES.values():
    for _key in ("HOST", "PORT", "PASSWORD", "REDIS_CLIENT_KWARGS"):
        del _queue_settings[_key]
    _queue_settings.update(REDIS_INMEM_SETTINGS)

# All resources are local, so a failure is caused by the data and repeats on every attempt.
# Retries would only delay the error message.
EXPORT_JOB_RETRY_INTERVALS = []
IMPORT_JOB_RETRY_INTERVALS = []

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": f"unix://{urllib.parse.quote(str(REDIS_SOCKET))}?db={REDIS_INMEM_DATABASES.CACHE}",
    },
    "media": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": CACHE_ROOT / "media",
        "TIMEOUT": CVAT_CHUNK_CACHE_TTL,
        "OPTIONS": {"MAX_ENTRIES": 2000},
    },
}

LOGGING["loggers"]["cvat"]["level"] = os.getenv("DJANGO_LOG_LEVEL", "INFO")
