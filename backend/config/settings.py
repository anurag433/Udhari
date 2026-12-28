import hashlib
import hmac
import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from corsheaders.defaults import default_headers
from cryptography.fernet import Fernet
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR.parent / '.env')


def _bool_env(name, default=False):
    raw = os.getenv(name)
    if raw is None or raw.strip() == '':
        return default
    value = raw.strip().lower()
    if value in ('1', 'true', 'yes', 'on'):
        return True
    if value in ('0', 'false', 'no', 'off'):
        return False
    raise ValueError(f'Invalid boolean value for {name}.')


def _csv_env(name, default=''):
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(',') if item.strip()]


def _origin_from_url(value):
    if not value:
        return ''
    parsed = urlparse(value.strip())
    if parsed.scheme in ('http', 'https') and parsed.netloc:
        return f'{parsed.scheme}://{parsed.netloc}'
    return ''


def _database_config(production):
    database_url = os.getenv('DATABASE_URL', '').strip()
    options = {'connect_timeout': int(os.getenv('DATABASE_CONNECT_TIMEOUT', '10'))}
    if database_url:
        parsed = urlparse(database_url)
        if parsed.scheme not in ('postgres', 'postgresql'):
            raise ValueError('DATABASE_URL must use the postgres:// or postgresql:// scheme.')
        query = parse_qs(parsed.query)
        for key in ('sslmode', 'sslrootcert', 'sslcert', 'sslkey', 'channel_binding'):
            if query.get(key):
                options[key] = query[key][0]
        if query.get('connect_timeout'):
            options['connect_timeout'] = int(query['connect_timeout'][0])
        config = {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': unquote(parsed.path.lstrip('/')),
            'USER': unquote(parsed.username or ''),
            'PASSWORD': unquote(parsed.password or ''),
            'HOST': parsed.hostname or '127.0.0.1',
            'PORT': str(parsed.port or 5432),
        }
    else:
        config = {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('DATABASE_NAME', 'udhari'),
            'USER': os.getenv('DATABASE_USER', 'udhari'),
            'PASSWORD': os.environ['DATABASE_PASSWORD'],
            'HOST': os.getenv('DATABASE_HOST', '127.0.0.1'),
            'PORT': os.getenv('DATABASE_PORT', '5432'),
        }
    sslmode = os.getenv('DATABASE_SSLMODE', '').strip()
    if sslmode:
        options['sslmode'] = sslmode
    sslrootcert = os.getenv('DATABASE_SSLROOTCERT', '').strip()
    if sslrootcert:
        options['sslrootcert'] = sslrootcert
    is_neon_pooler = '-pooler.' in config['HOST']
    if is_neon_pooler:
        options.setdefault('prepare_threshold', None)
    default_conn_max_age = '0' if (not production or is_neon_pooler) else '60'
    config.update(
        CONN_MAX_AGE=int(os.getenv('DATABASE_CONN_MAX_AGE', default_conn_max_age)),
        CONN_HEALTH_CHECKS=True,
        OPTIONS=options,
    )
    return config


SECRET_KEY = os.environ['DJANGO_SECRET_KEY']
if len(SECRET_KEY) < 40:
    raise RuntimeError('Set a strong DJANGO_SECRET_KEY before startup.')

INVITE_KEY = os.environ['INVITE_KEY']
Fernet(INVITE_KEY)

PRODUCTION = _bool_env('PRODUCTION', False)
if PRODUCTION and _bool_env('DEBUG', False):
    raise RuntimeError('DEBUG must remain disabled in production.')
DEBUG = False

_operator_route = os.getenv('OPERATOR_ROUTE') or hmac.new(SECRET_KEY.encode(), b'private-entry-v1', hashlib.sha256).hexdigest()[:40]
if not re.fullmatch(r'[A-Za-z0-9_-]{32,80}', _operator_route):
    raise ValueError('OPERATOR_ROUTE must be a randomly generated 32–80 character URL segment.')
OPERATOR_BASE = '/api/' + _operator_route + '/'
OPERATOR_DIST = Path(os.getenv('UDHARI_OPERATOR_ROOT') or (BASE_DIR / 'private-dist'))
OPERATOR_NETWORKS = tuple(ipaddress.ip_network(value) for value in _csv_env('OPERATOR_NETWORKS'))

ALLOWED_HOSTS = _csv_env('ALLOWED_HOSTS', 'localhost,127.0.0.1')
for _platform_host in (os.getenv('RENDER_EXTERNAL_HOSTNAME', '').strip(), os.getenv('RAILWAY_PUBLIC_DOMAIN', '').strip()):
    if _platform_host and _platform_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_platform_host)
if PRODUCTION and (not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS):
    raise RuntimeError('Configure explicit ALLOWED_HOSTS in production.')

CSRF_TRUSTED_ORIGINS = _csv_env('CSRF_TRUSTED_ORIGINS')
for _origin_candidate in (
    _origin_from_url(os.getenv('FRONTEND_URL', '')),
    _origin_from_url(os.getenv('BACKEND_URL', '')),
    _origin_from_url(os.getenv('RENDER_EXTERNAL_URL', '')),
):
    if _origin_candidate and _origin_candidate not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_origin_candidate)
if not CSRF_TRUSTED_ORIGINS and os.getenv('RAILWAY_PUBLIC_DOMAIN', '').strip():
    CSRF_TRUSTED_ORIGINS.append('https://' + os.getenv('RAILWAY_PUBLIC_DOMAIN', '').strip())

CORS_ALLOWED_ORIGINS = [
    _origin_from_url(item) or item
    for item in _csv_env('CORS_ALLOWED_ORIGINS')
]
if '*' in CORS_ALLOWED_ORIGINS:
    raise ValueError('Wildcard CORS_ALLOWED_ORIGINS is not permitted with credentialed sessions.')
for _cors_origin in CORS_ALLOWED_ORIGINS:
    if _cors_origin and _cors_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_cors_origin)
ALLOWED_FRONTEND_ORIGINS = tuple(
    dict.fromkeys(
        origin
        for origin in (*CORS_ALLOWED_ORIGINS, _origin_from_url(os.getenv('FRONTEND_URL', '')))
        if origin
    )
)
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = bool(CORS_ALLOWED_ORIGINS)
CORS_URLS_REGEX = r'^/api/v1/.*$'
CORS_ALLOW_HEADERS = (*default_headers, 'idempotency-key')
CORS_EXPOSE_HEADERS = ('content-disposition', 'x-request-id')

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'corsheaders',
    'rest_framework',
    'drf_yasg',
    'ledger',
    'operations',
]

MIDDLEWARE = [
    'ledger.http.RequestLog',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'operations.boundary.OperationsHeaders',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]

DATABASES = {'default': _database_config(PRODUCTION)}

TIME_ZONE = 'Asia/Kolkata'
USE_TZ = True
AUTH_USER_MODEL = 'ledger.User'
PASSWORD_HASHERS = ['django.contrib.auth.hashers.Argon2PasswordHasher']

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = _bool_env('SESSION_COOKIE_SECURE', PRODUCTION)
CSRF_COOKIE_SECURE = _bool_env('CSRF_COOKIE_SECURE', PRODUCTION)
SECURE_SSL_REDIRECT = _bool_env('SECURE_SSL_REDIRECT', PRODUCTION)
SECURE_REDIRECT_EXEMPT = [r'^healthz/?$', r'^livez/?$']
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https') if _bool_env('TRUST_PROXY_SSL_HEADER', PRODUCTION) else None
USE_X_FORWARDED_HOST = _bool_env('USE_X_FORWARDED_HOST', False)

_default_samesite = 'None' if (PRODUCTION and CORS_ALLOWED_ORIGINS) else 'Lax'
SESSION_COOKIE_SAMESITE = os.getenv('SESSION_COOKIE_SAMESITE', '').strip() or _default_samesite
CSRF_COOKIE_SAMESITE = os.getenv('CSRF_COOKIE_SAMESITE', '').strip() or _default_samesite
if (SESSION_COOKIE_SAMESITE.lower() == 'none' and not SESSION_COOKIE_SECURE) or (
    CSRF_COOKIE_SAMESITE.lower() == 'none' and not CSRF_COOKIE_SECURE
):
    raise ValueError('SameSite=None requires Secure cookies (PRODUCTION=1 / HTTPS).')
SESSION_COOKIE_DOMAIN = os.getenv('COOKIE_DOMAIN') or None
CSRF_COOKIE_DOMAIN = os.getenv('COOKIE_DOMAIN') or None
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7

SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '31536000' if PRODUCTION else '0'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = _bool_env('SECURE_HSTS_INCLUDE_SUBDOMAINS', PRODUCTION)
SECURE_HSTS_PRELOAD = _bool_env('SECURE_HSTS_PRELOAD', False) and PRODUCTION
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
SECURE_REFERRER_POLICY = 'same-origin'
CSRF_FAILURE_VIEW = 'ledger.common.csrf_failure'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
    'DEFAULT_PARSER_CLASSES': ['ledger.http.ObjectParser'],
    'EXCEPTION_HANDLER': 'ledger.common.errors',
    'URL_FORMAT_OVERRIDE': None,
    'DEFAULT_THROTTLE_CLASSES': ['rest_framework.throttling.UserRateThrottle', 'rest_framework.throttling.AnonRateThrottle'],
    'DEFAULT_THROTTLE_RATES': {'user': '900/hour', 'anon': '120/hour'},
}

STATIC_URL = '/static/'
STATIC_ROOT = Path(os.getenv('UDHARI_STATIC_ROOT') or (BASE_DIR / 'staticfiles'))
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
SPA_DIST = Path(os.getenv('UDHARI_WEB_ROOT') or (BASE_DIR.parent / 'client' / 'dist'))
SERVE_SPA = _bool_env('SERVE_SPA', PRODUCTION)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
DATA_UPLOAD_MAX_MEMORY_SIZE = 128000

_LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO' if PRODUCTION else 'WARNING').upper()
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {'private_access': {'()': 'operations.boundary.PrivateAccessLog'}},
    'formatters': {
        'standard': {'format': '%(asctime)s %(levelname)s %(name)s %(message)s'},
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'filters': ['private_access'],
            'formatter': 'standard',
        },
        'private_console': {
            'class': 'logging.StreamHandler',
            'filters': ['private_access'],
            'formatter': 'standard',
        },
    },
    'loggers': {
        'udhari.request': {'handlers': ['console'], 'level': _LOG_LEVEL, 'propagate': False},
        'udhari.security': {'handlers': ['console'], 'level': 'INFO', 'propagate': False},
        'django.db.backends': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
        'django.server': {'handlers': ['private_console'], 'level': 'INFO', 'propagate': False},
        'django.request': {'handlers': ['private_console'], 'level': 'INFO', 'propagate': False},
        'django.security': {'handlers': ['private_console'], 'level': 'INFO', 'propagate': False},
    },
}
