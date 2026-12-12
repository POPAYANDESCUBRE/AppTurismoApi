"""
Settings para ejecutar la suite de tests sin MySQL/PostgreSQL:

    python manage.py test apps --settings=core.settings.test

- SQLite en memoria.
- Sin migraciones (algunas usan SQL específico de PostgreSQL): las tablas se
  crean directamente desde los modelos.
- Caché local en memoria (los tests de throttling la limpian en setUp).
"""
from .base import *  # noqa: F401,F403

SECRET_KEY = 'test-secret-key-solo-para-tests'
DEBUG = False
ALLOWED_HOSTS = ['testserver', 'localhost']

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}
}


class _SinMigraciones(dict):
    def __contains__(self, item):
        return True

    def __getitem__(self, item):
        return None


MIGRATION_MODULES = _SinMigraciones()

PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']  # tests más rápidos
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'

TEST_RUNNER = 'core.test_runner.SqliteTestRunner'

# Los tests generan cientos de líneas INFO/WARNING (una por petición, logins fallidos…).
# Los tests que comprueban logs usan assertLogs, que no depende de este nivel.
from core.logging_estructurado import configuracion_logging  # noqa: E402

LOGGING = configuracion_logging('texto', 'ERROR')
