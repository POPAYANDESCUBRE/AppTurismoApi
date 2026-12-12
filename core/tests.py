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


class LogsEstructuradosTests(TestCase):
    """Checklist #30: id de petición, una línea por petición y eventos de seguridad sin datos personales."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def test_cada_respuesta_lleva_un_id_de_peticion(self):
        a = self.client.get('/health/')['X-Request-ID']
        b = self.client.get('/health/')['X-Request-ID']
        self.assertRegex(a, r'^[0-9a-f]{32}$')
        self.assertNotEqual(a, b)

    def test_reutiliza_un_id_entrante_valido_y_descarta_uno_peligroso(self):
        self.assertEqual(self.client.get('/health/', HTTP_X_REQUEST_ID='abc-123-def')['X-Request-ID'], 'abc-123-def')
        malo = self.client.get('/health/', HTTP_X_REQUEST_ID='x\n{"nivel":"falso"}')['X-Request-ID']
        self.assertRegex(malo, r'^[0-9a-f]{32}$')

    def test_linea_por_peticion_sin_query_string_ni_ip(self):
        with self.assertLogs('core.peticiones', level='INFO') as logs:
            resp = self.client.get('/health/?search=mi+casa', REMOTE_ADDR='181.1.2.3')
        record = logs.records[0]
        self.assertEqual((record.metodo, record.ruta, record.codigo), ('GET', '/health/', 200))
        self.assertEqual(record.request_id, resp['X-Request-ID'])
        self.assertIsNone(record.usuario_id)
        self.assertGreaterEqual(record.duracion_ms, 0)
        texto = str(vars(record))
        for dato in ('mi+casa', 'mi casa', '181.1.2.3'):
            self.assertNotIn(dato, texto)

    def test_registra_el_id_del_usuario_autenticado_por_jwt(self):
        from rest_framework_simplejwt.tokens import AccessToken
        from apps.usuarios.models import Usuario
        usuario = Usuario.objects.create(correo='log@example.com')
        token = str(AccessToken.for_user(usuario))
        with self.assertLogs('core.peticiones', level='INFO') as logs:
            self.client.get('/api/v1/me/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(logs.records[0].usuario_id, usuario.pk)
        self.assertNotIn('log@example.com', str(vars(logs.records[0])))

    def test_login_fallido_registra_huella_y_no_el_correo(self):
        with self.assertLogs('seguridad', level='WARNING') as logs:
            self.client.post('/api/v1/auth/login/', {'correo': 'Ana@Example.com', 'password': 'malamala'},
                             content_type='application/json')
        record = logs.records[0]
        from core.logging_estructurado import huella_cuenta
        self.assertEqual(record.evento, 'login_fallido')
        self.assertEqual(record.cuenta, huella_cuenta('ana@example.com'))
        self.assertNotIn('example.com', str(vars(record)).lower())

    def test_formato_json_una_linea_con_extras_y_sin_objeto_request(self):
        import json
        import logging
        from core.logging_estructurado import JsonFormatter, RequestIdFilter, request_id_var
        record = logging.LogRecord('seguridad', logging.WARNING, __file__, 1, 'login_fallido', None, None)
        record.evento = 'login_fallido'
        record.request = '<WSGIRequest: GET /x/?search=secreto>'
        token = request_id_var.set('id-de-prueba')
        try:
            RequestIdFilter().filter(record)
            linea = JsonFormatter().format(record)
        finally:
            request_id_var.reset(token)
        self.assertNotIn('\n', linea)
        datos = json.loads(linea)
        self.assertEqual(datos['request_id'], 'id-de-prueba')
        self.assertEqual(datos['evento'], 'login_fallido')
        self.assertEqual(datos['nivel'], 'WARNING')
        self.assertNotIn('secreto', linea)

    def test_railway_usa_json(self):
        from core.logging_estructurado import configuracion_logging
        self.assertEqual(configuracion_logging('json')['handlers']['console']['formatter'], 'json')
        self.assertEqual(configuracion_logging('cualquier-cosa')['handlers']['console']['formatter'], 'texto')


class ValidacionEntradasTests(TestCase):
    """Checklist #10: cada caso se comprobó primero contra el código anterior (201/200/500)."""

    def setUp(self):
        from django.core.cache import cache
        from rest_framework.test import APIClient
        from apps.lugaresturisticos.models import LugarTuristico
        from apps.usuarios.models import Usuario
        cache.clear()
        self.usuario = Usuario.objects.create(correo='ana@example.com')
        self.usuario.set_password('Popayan-Segura-2027')
        self.usuario.save()
        self.lugar = LugarTuristico.objects.create(nombre='Puente', descripcion='d', direccion='x',
                                                   latitud=2.44, longitud=-76.6)
        self.api = APIClient(raise_request_exception=False)
        self.api.force_authenticate(self.usuario)

    def _post(self, url, datos):
        return self.api.post(url, datos, format='json')

    # --- Permisos ---
    def test_turista_no_puede_anadir_imagenes_ni_etiquetas(self):
        for accion, datos in (('imagenes', {'url': 'https://malo.example/x.png'}), ('etiquetas', {'etiqueta': 'spam'})):
            with self.subTest(accion=accion):
                self.assertEqual(self._post(f'/api/v1/lugares/{self.lugar.id}/{accion}/', datos).status_code, 403)
                self.assertEqual(self.api.get(f'/api/v1/lugares/{self.lugar.id}/{accion}/').status_code, 200)
        self.assertFalse(self.lugar.imagenes.exists() or self.lugar.etiquetas.exists())

    def test_turista_no_puede_crear_ni_editar_notificaciones(self):
        self.assertEqual(self._post('/api/v1/notificaciones/', {'titulo': 'x', 'mensaje': 'y'}).status_code, 405)
        self.assertEqual(self.api.get('/api/v1/notificaciones/').status_code, 200)

    # --- Antes respondían 500 ---
    def test_id_entidad_cero_o_negativo_es_400(self):
        for url in ('/api/v1/favoritos/', '/api/v1/historial/', '/api/v1/valoraciones/'):
            for id_entidad in (0, -1):
                with self.subTest(url=url, id_entidad=id_entidad):
                    resp = self._post(url, {'tipo_entidad': 'lugarturistico', 'id_entidad': id_entidad, 'valoracion': 3})
                    self.assertEqual(resp.status_code, 400)

    def test_tipo_sin_id_es_400(self):
        self.assertEqual(self._post('/api/v1/favoritos/', {'tipo_entidad': 'lugarturistico'}).status_code, 400)

    def test_favorito_repetido_es_400(self):
        datos = {'tipo_entidad': 'lugarturistico', 'id_entidad': self.lugar.id}
        self.assertEqual(self._post('/api/v1/favoritos/', datos).status_code, 201)
        segundo = self._post('/api/v1/favoritos/', datos)
        self.assertEqual(segundo.status_code, 400)
        self.assertIn('favoritos', str(segundo.data))

    def test_flujos_normales_siguen_funcionando(self):
        self.assertEqual(self._post('/api/v1/historial/', {'tipo_entidad': 'lugarturistico', 'id_entidad': self.lugar.id}).status_code, 201)
        url = f'/api/v1/lugares/{self.lugar.id}/valoraciones/'
        self.assertEqual(self._post(url, {'valoracion': 5}).status_code, 201)  # me gusta
        self.assertEqual(self._post(url, {'valoracion': 4, 'texto': 'Muy bonito'}).status_code, 201)

    # --- Límites ---
    def test_comentario_limitado_a_2000_caracteres(self):
        url = f'/api/v1/lugares/{self.lugar.id}/valoraciones/'
        self.assertEqual(self._post(url, {'valoracion': 4, 'texto': 'a' * 2001}).status_code, 400)
        self.assertEqual(self._post(url, {'valoracion': 4, 'texto': 'a' * 2000}).status_code, 201)

    def test_registro_rechaza_contrasenas_debiles(self):
        from rest_framework.test import APIClient
        # 'nuevoexample1' se parece al correo: antes el validador de similitud no miraba `correo`
        for debil in ('1', '12345678', 'password', 'nuevoexample1'):
            with self.subTest(debil=debil):
                resp = APIClient().post('/api/v1/auth/registro/', {
                    'correo': 'nuevo@example.com', 'password': debil, 'acepta_politica': True}, format='json')
                self.assertEqual(resp.status_code, 400)
                self.assertIn('password', resp.data)

    def test_fecha_de_nacimiento_futura_es_400(self):
        self.assertEqual(self.api.patch('/api/v1/me/', {'fecha_nacimiento': '2999-01-01'}, format='json').status_code, 400)
        self.assertEqual(self.api.patch('/api/v1/me/', {'fecha_nacimiento': '1995-05-20'}, format='json').status_code, 200)

    # --- Robo de cuenta con un access token ---
    def test_cambiar_contrasena_o_correo_exige_la_actual(self):
        for datos in ({'password': 'Otra-Clave-Segura-9'}, {'correo': 'atacante@example.com'}):
            with self.subTest(datos=datos):
                resp = self.api.patch('/api/v1/me/', datos, format='json')
                self.assertEqual(resp.status_code, 400)
                self.assertIn('password_actual', resp.data)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('Popayan-Segura-2027'))
        self.assertEqual(self.usuario.correo, 'ana@example.com')

    def test_editar_nombre_no_pide_contrasena(self):
        resp = self.api.patch('/api/v1/me/', {'nombre': 'Ana María', 'correo': 'ana@example.com'}, format='json')
        self.assertEqual(resp.status_code, 200)

    def test_cambio_de_contrasena_valido_cierra_las_demas_sesiones(self):
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
        from rest_framework_simplejwt.tokens import RefreshToken
        RefreshToken.for_user(self.usuario)  # otra sesión abierta
        resp = self.api.patch('/api/v1/me/', {'password': 'Otra-Clave-Segura-9',
                                               'password_actual': 'Popayan-Segura-2027'}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn('password_actual', resp.data)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('Otra-Clave-Segura-9'))
        self.assertEqual(BlacklistedToken.objects.filter(token__user=self.usuario).count(), 1)


class DocsSoloEquipoEnProduccionTests(SimpleTestCase):
    def test_railway_restringe_api_docs_a_administradores(self):
        import importlib
        with mock.patch.dict(os.environ, {'DJANGO_SECRET_KEY': 'x', 'DATABASE_URL': 'postgres://u:p@127.0.0.1:1/x'}):
            railway = importlib.import_module('core.settings.railway')
        self.assertEqual(railway.SPECTACULAR_SETTINGS['SERVE_PERMISSIONS'], ['rest_framework.permissions.IsAdminUser'])
        self.assertEqual(railway.SPECTACULAR_SETTINGS['TITLE'], 'AppTurismo API')
