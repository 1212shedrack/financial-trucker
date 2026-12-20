"""
Django settings for Personal Financial Analytics and Management System (PFAMS).
"""

# import os
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse, urlunparse

from decouple import config, Csv


def build_database_config():
    """Return a Django DATABASES config
    that supports SQLite or Supabase PostgreSQL."""
    default_engine = 'django.db.backends.sqlite3'
    db_engine = config('DB_ENGINE', default=default_engine)
    database_url = config('DATABASE_URL', default='')
    is_vercel = config('VERCEL', default=False, cast=bool)

    if db_engine == 'django.db.backends.sqlite3' and not is_vercel:
        return {
            'ENGINE': db_engine,
            'NAME': config('DB_NAME', default=str(BASE_DIR / 'db.sqlite3')),
            'USER': config('DB_USER', default=''),
            'PASSWORD': config('DB_PASSWORD', default=''),
            'HOST': config('DB_HOST', default=''),
            'PORT': config('DB_PORT', default=''),
            'OPTIONS': {'timeout': 20},
        }

    if database_url:
        try:
            parsed = urlparse(database_url)
        except ValueError:
            scheme_and_auth, host_and_path = database_url.rsplit('@', 1)
            scheme, credentials = scheme_and_auth.split('://', 1)
            username, password = credentials.split(':', 1)
            escaped_url = (
                f'{scheme}://{quote(username, safe="")}'
                f':{quote(password, safe="")}@{host_and_path}'
            )
            parsed = urlparse(escaped_url)

        query_params = parse_qs(parsed.query)
        ssl_mode = query_params.get(
            'sslmode', [config('DB_SSLMODE', default='require')])[0]

        return {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': (
                parsed.path.lstrip('/')
                or config('DB_NAME', default='postgres')
            ),
            'USER': parsed.username or config('DB_USER', default='postgres'),
            'PASSWORD': parsed.password or config('DB_PASSWORD', default=''),
            'HOST': parsed.hostname or config('DB_HOST', default='localhost'),
            'PORT': str(parsed.port or config('DB_PORT', default='5432')),
            'OPTIONS': {'sslmode': ssl_mode},
        }

    if is_vercel:
        return {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': config('DB_NAME', default='postgres'),
            'USER': config('DB_USER', default='postgres'),
            'PASSWORD': config('DB_PASSWORD', default=''),
            'HOST': config('DB_HOST', default='localhost'),
            'PORT': config('DB_PORT', default='5432'),
            'OPTIONS': {
                'sslmode': config('DB_SSLMODE', default='require'),
            },
        }

    return {
        'ENGINE': db_engine,
        'NAME': config('DB_NAME', default='postgres'),
        'USER': config('DB_USER', default='postgres'),
        'PASSWORD': config('DB_PASSWORD', default=''),
        'HOST': config('DB_HOST', default='localhost'),
        'PORT': config('DB_PORT', default='5432'),
        'OPTIONS': {'sslmode': config('DB_SSLMODE', default='require')},
    }


def build_supabase_s3_endpoint(project_url):
    parsed = urlparse(project_url)
    hostname = parsed.hostname or ''
    if hostname.endswith('.supabase.co'):
        hostname = (
            hostname[:-len('.supabase.co')] + '.storage.supabase.co'
        )
        return urlunparse((
            parsed.scheme,
            hostname,
            '/storage/v1/s3',
            '',
            '',
            '',
        ))
    return f'{project_url.rstrip("/")}/storage/v1/s3'


BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = config('VERCEL', default=False, cast=bool)
USE_SUPABASE_STORAGE = config(
    'USE_SUPABASE_STORAGE',
    default=IS_VERCEL,
    cast=bool,
)
SUPABASE_URL = config('SUPABASE_URL', default='').rstrip('/')
SUPABASE_STORAGE_CONFIGURED = False

if USE_SUPABASE_STORAGE:
    SUPABASE_S3_ACCESS_KEY_ID = config(
        'SUPABASE_S3_ACCESS_KEY_ID', default=''
    )
    SUPABASE_S3_SECRET_ACCESS_KEY = config(
        'SUPABASE_S3_SECRET_ACCESS_KEY', default=''
    )
    SUPABASE_STORAGE_BUCKET = config('SUPABASE_STORAGE_BUCKET', default='')
    SUPABASE_S3_REGION = config('SUPABASE_S3_REGION', default='')
    SUPABASE_S3_ENDPOINT = config(
        'SUPABASE_S3_ENDPOINT',
        default=(
            build_supabase_s3_endpoint(SUPABASE_URL)
            if SUPABASE_URL else ''
        ),
    )
    SUPABASE_STORAGE_QUERYSTRING_AUTH = config(
        'SUPABASE_STORAGE_QUERYSTRING_AUTH',
        default=True,
        cast=bool,
    )
    SUPABASE_STORAGE_URL_EXPIRE = config(
        'SUPABASE_STORAGE_URL_EXPIRE',
        default=604800,  # 7 days (maximum allowed for S3 presigned URLs)
        cast=int,
    )
    # Names (never values) of required storage settings that are empty. Used
    # only for server-side diagnostics: logs and `manage.py check_storage`.
    SUPABASE_STORAGE_MISSING_SETTINGS = [
        name for name, value in (
            ('SUPABASE_URL', SUPABASE_URL),
            ('SUPABASE_S3_ACCESS_KEY_ID', SUPABASE_S3_ACCESS_KEY_ID),
            ('SUPABASE_S3_SECRET_ACCESS_KEY', SUPABASE_S3_SECRET_ACCESS_KEY),
            ('SUPABASE_STORAGE_BUCKET', SUPABASE_STORAGE_BUCKET),
            ('SUPABASE_S3_REGION', SUPABASE_S3_REGION),
            ('SUPABASE_S3_ENDPOINT', SUPABASE_S3_ENDPOINT),
        )
        if not value
    ]
    SUPABASE_STORAGE_CONFIGURED = not SUPABASE_STORAGE_MISSING_SETTINGS
else:
    SUPABASE_STORAGE_MISSING_SETTINGS = []


def build_default_storage_config():
    if USE_SUPABASE_STORAGE and not SUPABASE_STORAGE_CONFIGURED:
        return {
            'BACKEND': 'core.storage.UnconfiguredStorage',
        }

    if IS_VERCEL and not SUPABASE_STORAGE_CONFIGURED:
        return {
            'BACKEND': 'core.storage.UnconfiguredStorage',
        }

    if not USE_SUPABASE_STORAGE:
        return {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        }

    return {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'access_key': SUPABASE_S3_ACCESS_KEY_ID,
            'secret_key': SUPABASE_S3_SECRET_ACCESS_KEY,
            'bucket_name': SUPABASE_STORAGE_BUCKET,
            'endpoint_url': SUPABASE_S3_ENDPOINT,
            'region_name': SUPABASE_S3_REGION,
            'addressing_style': 'path',
            'signature_version': 's3v4',
            'querystring_auth': SUPABASE_STORAGE_QUERYSTRING_AUTH,
            'querystring_expire': SUPABASE_STORAGE_URL_EXPIRE,
            'default_acl': None,
            'file_overwrite': False,
        },
    }


SECRET_KEY = config(
    'SECRET_KEY',
    default='django-insecure-dev-key-change-in-production')
DEBUG = config('DEBUG', default=True, cast=bool)
ALLOWED_HOSTS = config('ALLOWED_HOSTS',
                       default='localhost,127.0.0.1',
                       cast=Csv())

CSRF_TRUSTED_ORIGINS = [
    'https://*.vercel.app',
    'http://localhost:8000',
    'http://127.0.0.1:8000',
]

DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

THIRD_PARTY_APPS = [
    'rest_framework',
]

LOCAL_APPS = [
    'core',
    'accounts',
    'transactions',
    'budgets',
    'goals',
    'analytics',
    'notifications',
    'reports',
    'accounts_wallet',
    'debts',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS
if USE_SUPABASE_STORAGE and SUPABASE_STORAGE_CONFIGURED:
    INSTALLED_APPS.append('storages')

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'personal_finance.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.global_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'personal_finance.wsgi.application'
ASGI_APPLICATION = 'personal_finance.asgi.application'

DATABASES = {'default': build_database_config()}
# Supabase transaction-mode pooler (port 6543, pgbouncer=true) does NOT support
# PostgreSQL server-side cursors. Django uses them by default for QuerySet
# iteration (pagination, ListView, etc.), causing:
#   InvalidCursorName: cursor "_django_curs_..." does not exist
# This forces Django to use client-side cursors instead.
DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.'
     'password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.'
     'password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.'
     'password_validation.NumericPasswordValidator'},
]

LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/'

SESSION_COOKIE_AGE = 86400
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
SESSION_ENGINE = 'django.contrib.sessions.backends.db'

CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SECURE = not DEBUG

SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

if not DEBUG:
    # Vercel handles SSL termination at the edge — enabling Django's
    # SECURE_SSL_REDIRECT causes infinite redirect loops on Vercel.
    SECURE_SSL_REDIRECT = not IS_VERCEL
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

LANGUAGE_CODE = 'en'
TIME_ZONE = 'Africa/Dar_es_Salaam'
USE_I18N = True
USE_TZ = True

LANGUAGES = [
    ('en', 'English'),
    ('sw', 'Swahili'),
]
LOCALE_PATHS = [BASE_DIR / 'locale']

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': build_default_storage_config(),
    'staticfiles': {
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if DEBUG
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        )
    },
}

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

EMAIL_BACKEND = config('EMAIL_BACKEND',
                       default='django.core.mail.'
                       'backends.console.EmailBackend')
EMAIL_HOST = config('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='noreply@pfams.com')

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS':
        'rest_framework.pagination.'
        'PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.MultiPartParser',
        'rest_framework.parsers.FormParser',
    ],
    'DATETIME_FORMAT': '%Y-%m-%dT%H:%M:%S%z',
    'DATE_FORMAT': '%Y-%m-%d',
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'pfams-cache',
    }
}

MESSAGE_TAGS = {
    # Bootstrap has no "alert-error" class; map Django's ERROR level to the
    # "danger" style so error flash messages are visible.
    40: 'danger',
}

MAX_UPLOAD_SIZE = 5242880  # 5 MB
ALLOWED_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/gif']
ALLOWED_DOCUMENT_TYPES = ['application/pdf']

DEFAULT_CURRENCY = 'TZS'
CURRENCY_SYMBOL = 'TSh'

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '[{asctime}] {levelname} {name} — {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'DEBUG' if DEBUG else 'WARNING',
    },
    'loggers': {
        'django': {'handlers': ['console'],
                   'level': 'WARNING', 'propagate': False},
        'pfams': {'handlers': ['console'],
                  'level': 'DEBUG', 'propagate': False},
    },
}
