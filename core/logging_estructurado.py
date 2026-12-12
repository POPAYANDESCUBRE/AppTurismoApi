"""
Logs estructurados (checklist #30).

- Cada petición recibe un id (`X-Request-ID`): se devuelve en la respuesta, aparece en todas las
  líneas de log de esa petición y se etiqueta en Sentry, para cruzar un log con un error.
- Una línea por petición (logger `core.peticiones`): método, ruta SIN query string (puede llevar
  texto de búsqueda), código, duración e id interno del usuario. Nunca IP, correo ni cuerpos:
  es la minimización que promete /legal/privacidad/.
- Eventos de seguridad (logger `seguridad`, ver `evento_seguridad`): la cuenta se identifica con un
  hash corto del correo, suficiente para ver ataques repetidos sin guardar el correo en claro.
- Formato JSON en Railway (`LOG_FORMAT=json`, una línea por evento, filtrable en su visor) y
  texto legible en local.
"""
import contextvars
import hashlib
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone

request_id_var = contextvars.ContextVar('request_id', default='-')

# Solo se acepta un id entrante con formato seguro (evita inyectar texto en los logs)
_ID_VALIDO = re.compile(r'^[A-Za-z0-9._-]{8,64}$')
_CABECERAS_ID = ('HTTP_X_REQUEST_ID', 'HTTP_X_RAILWAY_REQUEST_ID')

# Atributos propios de LogRecord: el resto son los `extra=` del llamador
_CAMPOS_RECORD = set(vars(logging.LogRecord('', 0, '', 0, '', None, None))) | {'message', 'asctime'}
# `request` (django.request / django.server) se imprimiría con su query string
_EXTRAS_EXCLUIDOS = {'request', 'server_time', 'request_id'}

seguridad_log = logging.getLogger('seguridad')
peticiones_log = logging.getLogger('core.peticiones')


def huella_cuenta(correo):
    """Hash corto y estable del correo: correlaciona intentos sin escribir el correo."""
    return hashlib.sha256((correo or '').strip().lower().encode()).hexdigest()[:12]


def evento_seguridad(evento, nivel=logging.WARNING, **campos):
    seguridad_log.log(nivel, evento, extra={'evento': evento, **campos})


class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record):
        datos = {
            'ts': datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec='milliseconds'),
            'nivel': record.levelname,
            'logger': record.name,
            'mensaje': record.getMessage(),
            'request_id': getattr(record, 'request_id', request_id_var.get()),
        }
        for clave, valor in record.__dict__.items():
            if clave not in _CAMPOS_RECORD and clave not in _EXTRAS_EXCLUIDOS and not clave.startswith('_'):
                datos[clave] = valor
        if record.exc_info:
            datos['excepcion'] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)


class TextoFormatter(logging.Formatter):
    """Texto para desarrollo: añade los `extra=` al final como clave=valor."""

    def format(self, record):
        linea = super().format(record)
        extras = ' '.join(
            f'{k}={v}' for k, v in record.__dict__.items()
            if k not in _CAMPOS_RECORD and k not in _EXTRAS_EXCLUIDOS and not k.startswith('_')
        )
        return f'{linea} {extras}' if extras else linea


def configuracion_logging(formato='texto', nivel='INFO'):
    formato = 'json' if str(formato).lower() == 'json' else 'texto'
    return {
        'version': 1,
        'disable_existing_loggers': False,
        'filters': {'request_id': {'()': 'core.logging_estructurado.RequestIdFilter'}},
        'formatters': {
            'json': {'()': 'core.logging_estructurado.JsonFormatter'},
            'texto': {
                '()': 'core.logging_estructurado.TextoFormatter',
                'format': '%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s',
            },
        },
        'handlers': {
            'console': {
                'class': 'logging.StreamHandler',
                'formatter': formato,
                'filters': ['request_id'],
            },
        },
        'root': {'handlers': ['console'], 'level': nivel},
        'loggers': {
            'django': {'handlers': ['console'], 'level': nivel, 'propagate': False},
            # Ya se registra cada petición en core.peticiones; esto solo duplicaría las 4xx
            'django.request': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
        },
    }


class RequestLogMiddleware:
    """Debe ir el primero en MIDDLEWARE para medir la petición completa."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        entrante = next((request.META[h] for h in _CABECERAS_ID if h in request.META), '')
        request_id = entrante if _ID_VALIDO.match(entrante) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        _etiquetar_sentry(request_id)
        inicio = time.monotonic()
        try:
            response = self.get_response(request)
            response['X-Request-ID'] = request_id
            if not request.path.startswith('/static/'):
                self._registrar(request, response.status_code, inicio)
            return response
        finally:
            request_id_var.reset(token)

    @staticmethod
    def _registrar(request, codigo, inicio):
        usuario = getattr(request, 'user', None)
        peticiones_log.log(
            logging.WARNING if codigo >= 500 else logging.INFO,
            'peticion',
            extra={
                'request_id': request_id_var.get(),
                'metodo': request.method,
                'ruta': request.path,
                'codigo': codigo,
                'duracion_ms': round((time.monotonic() - inicio) * 1000, 1),
                'usuario_id': usuario.pk if getattr(usuario, 'is_authenticated', False) else None,
            },
        )


def _etiquetar_sentry(request_id):
    try:
        import sentry_sdk
    except ImportError:
        return
    sentry_sdk.set_tag('request_id', request_id)
