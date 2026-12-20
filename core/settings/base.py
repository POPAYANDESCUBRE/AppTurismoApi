from pathlib import Path
import os
from datetime import timedelta

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.1/howto/deployment/checklist/

# Solo intentar obtener secretos de GCP si las credenciales están disponibles
if os.environ.get('GOOGLE_APPLICATION_CREDENTIALS'):
    from .gcp_secrets import get_secrets_from_gcp
    gcp_secrets_dict = get_secrets_from_gcp()
else:
    gcp_secrets_dict = {}

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = gcp_secrets_dict.get('DJANGO_SECRET_KEY', os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-fallback-do-not-use-in-prod'))

# SECURITY WARNING: don't run with debug turned on in production!


AUTH_USER_MODEL = 'usuarios.Usuario'

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'corsheaders',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'apps.alojamientos',
    'apps.eventos',
    'apps.lugaresturisticos',
    'apps.restaurantes',
    'apps.usuarios',
    'apps.gestiones',
    'apps.noticias',
    'apps.mascota',
    'apps.historial',
    'apps.notificaciones',
    'apps.legal',
    'drf_spectacular',
    'django_filters',
]


MIDDLEWARE = [
    # Id de petición + una línea de log por petición (core/logging_estructurado.py). Debe ir el primero.
    'core.logging_estructurado.RequestLogMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    # Comprime respuestas JSON (>200 bytes) si el cliente envía Accept-Encoding: gzip (Ktor/OkHttp lo hacen).
    # El token CSRF de Django va enmascarado por petición, lo que mitiga BREACH en las páginas del admin.
    'django.middleware.gzip.GZipMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]


ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'




# Password validation
# https://docs.djangoproject.com/en/5.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
        # Por defecto mira username/first_name/last_name/email, que este modelo no tiene:
        # sin esto no comparaba nada.
        'OPTIONS': {'user_attributes': ('correo', 'nombre', 'apellido', 'identificacion')},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

# Hora de Popayán: el admin interpreta y muestra las fechas en esta zona (con 'UTC', un evento escrito
# a las 8:00 quedaba a las 3:00 en Colombia). La BD sigue guardando UTC (USE_TZ) y la API devuelve
# las fechas con su desfase (-05:00). Datos escritos antes del cambio: comando corregir_fechas_eventos.
TIME_ZONE = 'America/Bogota'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.1/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
# Django 5.1 eliminó STATICFILES_STORAGE (se ignoraba sin avisar). En local y en los tests, almacenamiento
# simple; en Railway, WhiteNoise comprimido y con manifiesto (railway.py, BE-P10).
# 'default' (imágenes subidas): disco local; en Railway, Cloudflare R2 si hay variables R2_* (railway.py).
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


# Default primary key field type
# https://docs.djangoproject.com/en/5.1/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'



REST_FRAMEWORK = {  
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication', 
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated', 
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    # Rate limiting. Ojo: la app abre Explore con ~30 peticiones en paralelo,
    # por eso el límite de usuarios autenticados es holgado.
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '300/hour',
        'user': '3000/hour',
        'login': '10/minute',
        'registro': '5/hour',
        'recuperar': '5/hour',
        'avatar': '20/hour',
    },
    # Nº de proxies delante de Django (para obtener la IP real del cliente desde
    # X-Forwarded-For). None = usar REMOTE_ADDR (desarrollo local sin proxy).
    'NUM_PROXIES': None,
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'AppTurismo API',
    'DESCRIPTION': 'API documentation for the Descubre Popayán project.',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SECURITY': [{'bearerAuth': []}],
    'COMPONENTS': {
        'securitySchemes': {
            'bearerAuth': {
                'type': 'http',
                'scheme': 'bearer',
                'bearerFormat': 'JWT',
            }
        }
    }
}

# Validez del enlace de recuperación de contraseña (Django usa 3 días por defecto).
PASSWORD_RESET_TIMEOUT = 60 * 60

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=1),  
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),    
    'ROTATE_REFRESH_TOKENS': False,                
    'BLACKLIST_AFTER_ROTATION': True,               
}

CORS_ALLOWED_ORIGINS = [
    "http://localhost:8080",  
    "http://127.0.0.1:8080", 
]

CORS_ALLOW_CREDENTIALS = True

CORS_ALLOW_METHODS = ['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS']

CORS_ALLOW_HEADERS = ['content-type', 'authorization', 'x-csrftoken']

CSRF_TRUSTED_ORIGINS = [
    "https://appturismo-backend-414542781310.us-central1.run.app",
]


# Cookies (checklist #49; descritas en /legal/cookies/, que lee estos valores).
# La API usa JWT y no pone cookies: solo las ponen el panel admin, /api/docs/ y la página web de
# restablecer contraseña. Las dos son técnicas (no hay analítica ni publicidad).
# - sessionid: 8 h en vez de las 2 semanas por defecto. El enlace de recuperación caduca en 1 h y
#   una sesión del admin no necesita sobrevivir a la jornada.
# - csrftoken: dura hasta cerrar el navegador (por defecto, 1 año).
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_AGE = None
CSRF_COOKIE_SAMESITE = 'Lax'

# Logs estructurados (checklist #30): texto en local; railway.py usa JSON (LOG_FORMAT).
from core.logging_estructurado import configuracion_logging  # noqa: E402

LOGGING = configuracion_logging(os.environ.get('LOG_FORMAT', 'texto'), os.environ.get('LOG_LEVEL', 'INFO'))
