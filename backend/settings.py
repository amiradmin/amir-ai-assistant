import os, secrets
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY") or secrets.token_hex(32)
DEBUG = False
ALLOWED_HOSTS = ["localhost","127.0.0.1","market-api"]
ROOT_URLCONF = "backend.urls"
WSGI_APPLICATION = "backend.wsgi.application"
INSTALLED_APPS = ["django.contrib.auth","django.contrib.contenttypes","rest_framework"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware","django.middleware.common.CommonMiddleware"]
DATABASES = {"default":{"ENGINE":"django.db.backends.postgresql","NAME":os.getenv("PGDATABASE","amir"),"USER":os.getenv("PGUSER","amir"),"PASSWORD":os.getenv("PGPASSWORD",""),"HOST":os.getenv("PGHOST","timescaledb"),"PORT":os.getenv("PGPORT","5432")}}
USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
REST_FRAMEWORK = {"DEFAULT_AUTHENTICATION_CLASSES":[],"UNAUTHENTICATED_USER":None,"DEFAULT_RENDERER_CLASSES":["rest_framework.renderers.JSONRenderer"]}
