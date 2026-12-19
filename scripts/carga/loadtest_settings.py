# Ajustes SOLO para la prueba de carga (#24), NUNCA en producción: los de desarrollo (MySQL local) con DEBUG apagado
# y límites de peticiones altos, porque todos los usuarios simulados salen de la misma IP.
from core.settings.local import *  # noqa

DEBUG = False
ALLOWED_HOSTS = ['*']
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    'DEFAULT_THROTTLE_RATES': {
        'anon': '1000000/hour', 'user': '1000000/hour', 'login': '1000000/minute',
        'registro': '1000000/hour', 'recuperar': '1000000/hour',
    },
}
