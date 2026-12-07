"""Configuración del Catálogo de Productos. Lo secreto se lee del .env."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def env(nombre, defecto=''):
    return os.environ.get(nombre, '').strip() or defecto


DEBUG = env('DEBUG', 'False').lower() in ('true', '1', 'si', 'sí')
SECRET_KEY = env('SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured('Falta SECRET_KEY en el .env')
ALLOWED_HOSTS = [h.strip() for h in env('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if h.strip()]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',
    'rest_framework',
    'apps.catalogo',
    'apps.alojamiento',
    'apps.api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]

# --- Base de datos: MySQL en el servidor, SQLite en tu PC ---
DB_ENGINE = env('DB_ENGINE', 'sqlite').lower()
if DB_ENGINE == 'mysql':
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': env('DB_NAME'),
        'USER': env('DB_USER'),
        'PASSWORD': env('DB_PASSWORD'),
        'HOST': env('DB_HOST', 'localhost'),
        'PORT': env('DB_PORT', '3306'),
        # Abrir la conexión es lo más lento: se deja abierta para las siguientes páginas
        'CONN_MAX_AGE': 300,
        'CONN_HEALTH_CHECKS': True,
        'OPTIONS': {'charset': 'utf8mb4', 'connect_timeout': 10, 'init_command': "SET sql_mode='STRICT_TRANS_TABLES'"},
    }}
    # cPanel abre varios procesos: el límite de peticiones se cuenta en una tabla común
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.db.DatabaseCache', 'LOCATION': 'cache_api'}}
elif DB_ENGINE == 'sqlite' and DEBUG:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'db.sqlite3'}}
else:
    raise ImproperlyConfigured('DB_ENGINE debe ser mysql (o sqlite, solo con DEBUG=True). Revisa el .env')

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.' + v} for v in (
        'UserAttributeSimilarityValidator', 'MinimumLengthValidator',
        'CommonPasswordValidator', 'NumericPasswordValidator')
]

LANGUAGE_CODE = 'es'
TIME_ZONE = 'America/Santo_Domingo'
USE_I18N = True
USE_TZ = True

# --- Fotos: Cloudflare R2, o media/ en tu PC si R2 no está configurado ---
R2 = {n: env(n) for n in ('R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_BUCKET', 'R2_ENDPOINT', 'R2_PUBLIC_URL')}
USA_R2 = all(R2.values())
if not USA_R2 and (any(R2.values()) or not DEBUG):
    raise ImproperlyConfigured('Faltan datos de R2 en el .env: ' + ', '.join(n for n, v in R2.items() if not v))

if USA_R2:
    from botocore.config import Config

    _url_publica = R2['R2_PUBLIC_URL'].rstrip('/')
    if not _url_publica.startswith('https://'):
        raise ImproperlyConfigured('R2_PUBLIC_URL debe empezar con https://')
    almacen_fotos = {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'access_key': R2['R2_ACCESS_KEY_ID'],
            'secret_key': R2['R2_SECRET_ACCESS_KEY'],
            'bucket_name': R2['R2_BUCKET'],
            # Cloudflare muestra la dirección con el bucket al final; aquí va sin él
            'endpoint_url': R2['R2_ENDPOINT'].rstrip('/').removesuffix('/' + R2['R2_BUCKET']),
            'region_name': 'auto',
            'custom_domain': _url_publica.removeprefix('https://'),
            'querystring_auth': False,
            'default_acl': None,
            'file_overwrite': True,
            'object_parameters': {'CacheControl': 'public, max-age=31536000'},
            'client_config': Config(
                signature_version='s3v4', s3={'addressing_style': 'path'},
                connect_timeout=10, read_timeout=30,
                request_checksum_calculation='when_required', response_checksum_validation='when_required'),
        },
    }
else:
    almacen_fotos = {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
        'OPTIONS': {'allow_overwrite': True},
    }

STORAGES = {
    'default': almacen_fotos,
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

# --- API ---
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['apps.api.seguridad.AutenticacionClave'],
    'DEFAULT_PERMISSION_CLASSES': ['apps.api.seguridad.TieneClave'],
    'DEFAULT_THROTTLE_CLASSES': ['apps.api.seguridad.LimitePorClave'],
    'DEFAULT_THROTTLE_RATES': {'clave': env('API_LIMITE', '120/min')},
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
}

# --- Seguridad en el servidor ---
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    CSRF_TRUSTED_ORIGINS = ['https://' + h.replace('*', '').lstrip('.') for h in ALLOWED_HOSTS if h != '*']

# Para no mezclarse con otro sistema abierto en el mismo equipo
SESSION_COOKIE_NAME = 'catalogo_sesion'
CSRF_COOKIE_NAME = 'catalogo_csrf'

# Los errores quedan en stderr.log, en la carpeta de la aplicación en cPanel
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'errores': {'class': 'logging.StreamHandler', 'level': 'ERROR', 'filters': ['en_servidor']}},
    'filters': {'en_servidor': {'()': 'django.utils.log.RequireDebugFalse'}},
    'root': {'handlers': ['errores']},
}
