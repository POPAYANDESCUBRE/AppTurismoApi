import os
from unittest import mock

from django.test import SimpleTestCase, TestCase

from core.observability import init_sentry, limpiar_evento


class LimpiezaEventosSentryTests(SimpleTestCase):
    def _evento(self):
        return {
            'logger': 'django.request',
            'request': {
                'url': 'https://api.example.com/api/v1/auth/registro/',
                'method': 'POST',
                'data': {'correo': 'ana@example.com', 'password': 'secreta'},
                'cookies': {'sessionid': 'abc'},
                'env': {'REMOTE_ADDR': '181.1.2.3'},
                'query_string': 'search=mi+casa',
                'headers': {'Authorization': 'Bearer eyJ...', 'User-Agent': 'okhttp', 'X-Forwarded-For': '181.1.2.3'},
            },
            'user': {'id': 7, 'email': 'ana@example.com', 'ip_address': '181.1.2.3'},
        }

    def test_elimina_datos_personales(self):
        ev = limpiar_evento(self._evento())
        req = ev['request']
        self.assertNotIn('data', req)
        self.assertNotIn('cookies', req)
        self.assertNotIn('env', req)
        self.assertEqual(req['headers'], {'User-Agent': 'okhttp'})
        self.assertEqual(req['query_string'], '[filtrado]')
        self.assertEqual(ev['user'], {'id': 7})
        self.assertNotIn('ana@example.com', repr(ev))
        self.assertNotIn('181.1.2.3', repr(ev))

    def test_descarta_hosts_no_permitidos(self):
        self.assertIsNone(limpiar_evento({'logger': 'django.security.DisallowedHost'}))

    @mock.patch.dict(os.environ, {'SENTRY_DSN': ''})
    def test_sin_dsn_no_se_activa(self):
        self.assertFalse(init_sentry())

    def test_con_dsn_arranca_sin_recoger_datos_personales(self):
        """Regresión: en Sentry 3.x `send_default_pii` no existe y tumbaba el arranque."""
        import sentry_sdk
        with mock.patch.dict(os.environ, {'SENTRY_DSN': 'https://abc123@o0.ingest.sentry.io/1'}):
            self.assertTrue(init_sentry())
        try:
            opciones = sentry_sdk.get_client().options
            self.assertIs(opciones['before_send'], limpiar_evento)
            self.assertFalse(opciones['data_collection']['user_info'])
            self.assertEqual(opciones['data_collection']['http_bodies'], [])
            self.assertFalse(opciones['data_collection']['stack_frame_variables'])
        finally:
            sentry_sdk.init()  # desactiva el cliente para el resto de tests



def _vista_que_falla(request):
    raise RuntimeError('fallo de prueba')


from django.urls import path  # noqa: E402

urlpatterns = [path('falla/', _vista_que_falla)]


class Sentry500ExtremoAExtremoTests(SimpleTestCase):
    def test_error_500_llega_sin_datos_personales(self):
        import json
        import sentry_sdk
        from django.test import Client, override_settings
        from sentry_sdk.transport import Transport

        enviados = []

        class TransporteFalso(Transport):
            def capture_envelope(self, envelope):
                for item in envelope.items:
                    if item.type == 'event':
                        enviados.append(item.payload.json)

        with mock.patch.dict(os.environ, {'SENTRY_DSN': 'https://abc123@o0.ingest.sentry.io/1'}):
            init_sentry()
        sentry_sdk.get_client().transport = TransporteFalso()
        try:
            with override_settings(ROOT_URLCONF='core.tests', DEBUG_PROPAGATE_EXCEPTIONS=False):
                cliente = Client(raise_request_exception=False)
                resp = cliente.post('/falla/?search=mi+casa', data=json.dumps({'correo': 'ana@example.com', 'password': 'x'}),
                                    content_type='application/json', HTTP_AUTHORIZATION='Bearer eyJtoken',
                                    HTTP_COOKIE='sessionid=abc', REMOTE_ADDR='181.1.2.3')
            self.assertEqual(resp.status_code, 500)
            sentry_sdk.flush()
            self.assertEqual(len(enviados), 1, 'el 500 debe reportarse una vez')
            texto = json.dumps(enviados[0])
            self.assertIn('fallo de prueba', texto)
            for dato in ('ana@example.com', 'eyJtoken', 'sessionid', '181.1.2.3', 'mi+casa', 'mi casa'):
                self.assertNotIn(dato, texto, dato)
        finally:
            sentry_sdk.init()


class HealthCheckTests(TestCase):
    """`/health/` es el healthcheckPath de Railway (railway.json)."""

    def test_ok_con_base_de_datos(self):
        resp = self.client.get('/health/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {'status': 'ok', 'database': 'ok'})

    def test_503_si_la_base_de_datos_no_responde(self):
        from django.db import OperationalError
        with mock.patch('core.views.connection.cursor', side_effect=OperationalError('sin conexión')), \
                self.assertLogs('core.views', level='ERROR'):
            resp = self.client.get('/health/')
        self.assertEqual(resp.status_code, 503)
        # La causa va a los logs, no a la respuesta pública.
        self.assertNotIn('sin conexión', resp.content.decode())

    def test_exento_de_la_redireccion_https_en_produccion(self):
        """Regresión: el healthcheck de Railway llega por HTTP interno sin X-Forwarded-Proto.

        Con SECURE_SSL_REDIRECT recibía un 301 y Railway daba el despliegue por fallido.
        """
        import importlib
        import sys
        from django.test import override_settings
        entorno = {'DJANGO_SECRET_KEY': 'solo-para-tests', 'DATABASE_URL': '', 'SENTRY_DSN': '', 'DEBUG': 'False'}
        with mock.patch.dict(os.environ, entorno):
            sys.modules.pop('core.settings.railway', None)
            railway = importlib.import_module('core.settings.railway')
        with override_settings(SECURE_SSL_REDIRECT=railway.SECURE_SSL_REDIRECT,
                               SECURE_REDIRECT_EXEMPT=railway.SECURE_REDIRECT_EXEMPT):
            self.assertEqual(self.client.get('/health/').status_code, 200)
            # El resto de la API sigue redirigiendo a HTTPS.
            self.assertEqual(self.client.get('/api/v1/me/').status_code, 301)
