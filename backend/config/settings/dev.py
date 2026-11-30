"""Dasturchi muhiti."""
from .base import *  # noqa

DEBUG = True
OTP_DEV_ECHO = True          # OTP kodi API javobida qaytadi — SMS shart emas
CORS_ALLOW_ALL_ORIGINS = True
DATABASES["default"]["CONN_MAX_AGE"] = 0   # runserver har so'rovga yangi oqim ochadi — ulanish saqlanmasin (aks holda «too many clients»)
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True   # fon vazifalar darhol, brokersiz
STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
