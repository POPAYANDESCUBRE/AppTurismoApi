"""
Configuración de Django para Railway
"""
import os
import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from core.almacenamiento import configuracion_r2
from .base import *

# SECURITY WARNING: keep the secret key used in production secret!
# Sin valor por defecto: si falta la variable, el arranque falla en vez de usar una clave conocida.
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY no está configurada en las variables de Railway")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get('DEBUG', 'False') == 'True'

# Allowed hosts - Railway proporciona RAILWAY_PUBLIC_DOMAIN
ALLOWED_HOSTS = [
    os.environ.get('RAILWAY_PUBLIC_DOMAIN', ''),
    'localhost',
    '127.0.0.1',
    '.railway.app',  # Todos los subdominios de Railway
]
# Dominios propios (p. ej. api.popayandescubre.com), separados por comas.
# Sin esto, Django responde 400 a cualquier petición que llegue por un dominio personalizado.
ALLOWED_HOSTS += [h.strip() for h in os.environ.get('ALLOWED_HOSTS', '').split(',') if h.strip()]

# Database - Railway proporciona DATABASE_URL automáticamente
# Durante el build, usar SQLite temporal
database_url = os.environ.get('DATABASE_URL', '')

# Solo usar PostgreSQL si DATABASE_URL empieza con postgresql://
if database_url.startswith('postgresql://') or database_url.startswith('postgres://'):
    DATABASES = {
        'default': dj_database_url.config(
            default=database_url,
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
else:
    # Fallback a SQLite para build/collectstatic o cuando no hay DATABASE_URL
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': '/tmp/build.db',
        }
    }

# CORS para producción
CORS_ALLOWED_ORIGINS = [
    "http://localhost:8080",
    "http://127.0.0.1:8080",
]

# CSRF - agrega el dominio publico de Railway al heredado de base.py
railway_public_domain = os.environ.get('RAILWAY_PUBLIC_DOMAIN', '')
if railway_public_domain:
    CSRF_TRUSTED_ORIGINS = CSRF_TRUSTED_ORIGINS + [f"https://{railway_public_domain}"]

# Las apps nativas (Android/iOS) no aplican CORS (solo los navegadores lo hacen),
# así que no hace falta abrirlo a todos los orígenes: basta CORS_ALLOWED_ORIGINS.
CORS_ALLOW_ALL_ORIGINS = False

# Rate limiting detrás del proxy de Railway: la IP real del cliente viene en X-Forwarded-For.
# Sin esto, todas las peticiones parecen venir de la IP del proxy y comparten el mismo límite.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    'NUM_PROXIES': int(os.environ.get('THROTTLE_NUM_PROXIES', '1')),
}

# Caché compartida entre los workers de gunicorn (contadores de throttling y bloqueo de login).
# Usa la base de datos existente; la tabla se crea con `python manage.py createcachetable`.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'django_cache',
    }
}

# Static files (whitenoise ya debe estar configurado en base.py)
STATIC_ROOT = os.path.join(BASE_DIR.parent, 'staticfiles')

# Media files
MEDIA_ROOT = os.path.join(BASE_DIR.parent, 'media')
MEDIA_URL = '/media/'

# Imágenes subidas en Cloudflare R2 si están las variables R2_* (BE-P8, ver core/almacenamiento.py).
# Sin ellas quedan en el disco del contenedor, que se borra en cada despliegue: check --deploy avisa.
_almacenamiento_r2 = configuracion_r2(os.environ)
if _almacenamiento_r2:
    STORAGES = {**STORAGES, 'default': _almacenamiento_r2}

# Estáticos (admin, /api/docs/) comprimidos y con hash en el nombre, servidos por WhiteNoise con caché larga
# (BE-P10). Exige `collectstatic` antes de arrancar: sin el manifiesto, las páginas que usan {% static %}
# dan 500. Lo ejecutan el build (nixpacks.toml), el arranque (railway.json) y el Procfile.
STORAGES = {**STORAGES, 'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'}}

# Logs estructurados en JSON: una línea por evento, filtrable en el visor de Railway
# (p. ej. @logger:seguridad o @codigo:500). Ver core/logging_estructurado.py.
LOGGING = configuracion_logging(os.environ.get('LOG_FORMAT', 'json'), os.environ.get('LOG_LEVEL', 'INFO'))

# Railway termina TLS en su proxy y reenvia por HTTP interno con este header;
# sin esto, request.is_secure() siempre es False y SECURE_SSL_REDIRECT causa
# un bucle infinito de redirects.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Security settings for production
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    # El healthcheck de Railway llega por HTTP interno, sin X-Forwarded-Proto:
    # con la redirección recibiría un 301 y daría el despliegue por fallido.
    SECURE_REDIRECT_EXEMPT = [r'^health/$']
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    # HSTS: el navegador solo usará HTTPS con este dominio durante 1 año.
    # Sin includeSubDomains/preload porque *.railway.app es un dominio compartido;
    # actívalos solo con un dominio propio y servido 100% por HTTPS.
    SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False

# Correo saliente (recuperación de contraseña). Sin EMAIL_HOST la recuperación responde 503
# ("no disponible") y `check --deploy` emite el aviso usuarios.W001. Ver DEPLOYMENT.md.
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'webmaster@localhost')

# Seguimiento de errores (Sentry): solo si SENTRY_DSN está definida. Ver core/observability.py
from core.observability import init_sentry  # noqa: E402

init_sentry()


# /api/docs/ (esquema OpenAPI + Swagger) solo para el equipo: describe toda la API y Swagger carga
# su JavaScript desde un CDN externo. Se entra con la sesión del panel admin (/admin/).
SPECTACULAR_SETTINGS = {
    **SPECTACULAR_SETTINGS,
    'SERVE_PERMISSIONS': ['rest_framework.permissions.IsAdminUser'],
    'SERVE_AUTHENTICATION': [
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ],
}
