"""
Seguimiento de errores en producción con Sentry.

Se activa solo si existe la variable de entorno SENTRY_DSN. Política de datos: no se envía
información personal (ni IP, ni cookies, ni cabeceras de autenticación, ni cuerpos de petición,
que pueden contener correos o contraseñas). Sentry figura como encargado en /legal/privacidad/.
"""
import os

# Errores que no indican un fallo del servidor: escáneres que prueban hosts falsos, etc.
_IGNORAR = {'django.security.DisallowedHost'}

_CABECERAS_SENSIBLES = {'authorization', 'cookie', 'x-forwarded-for', 'x-real-ip', 'x-csrftoken'}


def limpiar_evento(event, hint=None):
    """before_send: descarta ruido y elimina datos personales del evento."""
    if event.get('logger') in _IGNORAR:
        return None

    request = event.get('request')
    if isinstance(request, dict):
        request.pop('data', None)
        request.pop('cookies', None)
        request.pop('env', None)  # incluye REMOTE_ADDR
        if isinstance(request.get('headers'), dict):
            request['headers'] = {
                k: v for k, v in request['headers'].items() if k.lower() not in _CABECERAS_SENSIBLES
            }
        # Los parámetros de búsqueda pueden contener texto libre del usuario
        if request.get('query_string'):
            request['query_string'] = '[filtrado]'

    user = event.get('user')
    if isinstance(user, dict):
        # Solo el id interno, nunca correo, nombre ni IP
        event['user'] = {'id': user['id']} if 'id' in user else {}
    return event


def init_sentry():
    dsn = os.environ.get('SENTRY_DSN', '').strip()
    if not dsn:
        return False

    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration

    sentry_sdk.init(
        dsn=dsn,
        integrations=[DjangoIntegration()],
        environment=os.environ.get('SENTRY_ENVIRONMENT', 'production'),
        release=os.environ.get('RAILWAY_GIT_COMMIT_SHA') or None,
        # Sentry 3.x: `send_default_pii` ya no existe; la recogida se controla aquí.
        # before_send (limpiar_evento) actúa además como segunda barrera.
        data_collection={
            'user_info': False,
            'cookies': {'mode': 'off'},
            'http_headers': {'request': {'mode': 'allowlist', 'terms': ['user-agent', 'content-type', 'accept-language']}},
            'http_bodies': [],
            'url_query_params': {'mode': 'off'},
            'database_query_data': False,
            # Las variables locales de la traza pueden contener contraseñas o correos
            'stack_frame_variables': False,
        },
        traces_sample_rate=float(os.environ.get('SENTRY_TRACES_SAMPLE_RATE', '0')),
        before_send=limpiar_evento,
    )
    return True
