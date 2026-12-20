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


class ImagenesEnDesarrolloTests(SimpleTestCase):
    """Las imágenes de media/ se sirven en local (DEBUG=True) y nunca desde Django en producción."""

    def _urls(self, debug):
        import importlib
        from django.test import override_settings
        from django.urls import clear_url_caches
        import core.urls
        with override_settings(DEBUG=debug):
            importlib.reload(core.urls)
        clear_url_caches()
        return core.urls

    def tearDown(self):
        self._urls(False)

    def test_en_local_se_sirve_una_imagen_real_del_repo(self):
        from django.conf import settings
        from django.test import override_settings
        imagen = next((settings.BASE_DIR.parent / 'media' / 'imagenes').rglob('*.jpg'))
        url = '/media/' + imagen.relative_to(settings.BASE_DIR.parent / 'media').as_posix()
        self._urls(True)
        with override_settings(DEBUG=True):
            resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'image/jpeg')

    def test_en_produccion_django_no_sirve_media(self):
        from django.conf import settings
        imagen = next((settings.BASE_DIR.parent / 'media' / 'imagenes').rglob('*.jpg'))
        url = '/media/' + imagen.relative_to(settings.BASE_DIR.parent / 'media').as_posix()
        self._urls(False)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_no_permite_salir_de_media(self):
        from django.test import override_settings
        self._urls(True)
        with override_settings(DEBUG=True):
            # 404 o 400 (SuspiciousFileOperation): lo importante es que nunca devuelva el archivo
            for url in ('/media/../manage.py', '/media/%2e%2e/manage.py', '/media/..%2fcore/settings/base.py'):
                self.assertIn(self.client.get(url).status_code, (400, 404), url)


class ImagenesOptimizadasTests(TestCase):
    """#16/#18: al subir, la imagen se reduce, pierde el EXIF (puede llevar GPS) y genera miniatura."""

    def setUp(self):
        import shutil
        import tempfile
        from django.test import override_settings
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        ajuste = override_settings(MEDIA_ROOT=self.media)
        ajuste.enable()
        self.addCleanup(ajuste.disable)

    @staticmethod
    def _jpeg(ancho, alto, exif_gps=False, orientacion=None):
        import io
        from PIL import Image
        imagen = Image.new('RGB', (ancho, alto), (200, 120, 40))
        exif = Image.Exif()
        if exif_gps:
            exif[0x8825] = {2: (2.0, 26.0, 30.0), 4: (76.0, 36.0, 22.0)}  # GPSInfo (Popayán)
            exif[0x010F] = 'CamaraDePrueba'  # Make
        if orientacion:
            exif[0x0112] = orientacion
        salida = io.BytesIO()
        imagen.save(salida, format='JPEG', exif=exif)
        return salida.getvalue()

    def _lugar(self, contenido, nombre='foto.jpg'):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.lugaresturisticos.models import LugarTuristico
        lugar = LugarTuristico(nombre=f'L{LugarTuristico.objects.count()}', descripcion='d', direccion='x',
                               latitud=2.44, longitud=-76.6)
        lugar.imagen = SimpleUploadedFile(nombre, contenido, content_type='image/jpeg')
        lugar.save()
        return lugar

    def test_reduce_quita_exif_y_genera_miniatura(self):
        from PIL import Image
        lugar = self._lugar(self._jpeg(5000, 2813, exif_gps=True))
        with Image.open(lugar.imagen.path) as normal, Image.open(lugar.imagen_miniatura.path) as mini:
            self.assertEqual(normal.size, (1600, 900))
            self.assertEqual(max(mini.size), 640)
            self.assertEqual(normal.format, 'JPEG')
            for img in (normal, mini):
                exif = img.getexif()
                self.assertNotIn(0x8825, exif)  # sin GPS
                self.assertNotIn(0x010F, exif)  # sin cámara
        self.assertIn('/miniaturas/', lugar.imagen_miniatura.name)

    def test_aplica_la_orientacion_del_exif(self):
        from PIL import Image
        lugar = self._lugar(self._jpeg(800, 400, orientacion=6))  # 6 = girar 90°
        with Image.open(lugar.imagen.path) as normal:
            self.assertEqual(normal.size, (400, 800))

    def test_no_amplia_imagenes_pequenas(self):
        from PIL import Image
        lugar = self._lugar(self._jpeg(300, 200))
        with Image.open(lugar.imagen.path) as normal, Image.open(lugar.imagen_miniatura.path) as mini:
            self.assertEqual(normal.size, (300, 200))
            self.assertEqual(mini.size, (300, 200))

    def test_png_con_transparencia_sigue_siendo_png(self):
        import io
        from PIL import Image
        salida = io.BytesIO()
        Image.new('RGBA', (2000, 1000), (0, 0, 0, 0)).save(salida, format='PNG')
        lugar = self._lugar(salida.getvalue(), 'logo.png')
        with Image.open(lugar.imagen.path) as normal:
            self.assertEqual((normal.format, normal.mode), ('PNG', 'RGBA'))
            self.assertEqual(normal.size, (1600, 800))

    def test_archivo_corrupto_no_impide_guardar(self):
        lugar = self._lugar(b'esto no es una imagen')
        self.assertTrue(lugar.pk)
        self.assertFalse(lugar.imagen_miniatura)

    def test_recalcular_rating_no_regenera_la_miniatura(self):
        lugar = self._lugar(self._jpeg(1000, 800))
        mini = lugar.imagen_miniatura.name
        lugar.rating_avg = 4.5
        lugar.save(update_fields=['rating_avg'])
        lugar.refresh_from_db()
        self.assertEqual(lugar.imagen_miniatura.name, mini)

    def test_la_api_devuelve_la_miniatura(self):
        from rest_framework.test import APIClient
        from apps.usuarios.models import Usuario
        lugar = self._lugar(self._jpeg(2000, 1000))
        api = APIClient()
        api.force_authenticate(Usuario.objects.create(correo='img@example.com'))
        datos = api.get(f'/api/v1/lugares/{lugar.id}/').data
        self.assertTrue(datos['imagen_miniatura'].startswith('http://testserver/'))
        self.assertIn('_mini', datos['imagen_miniatura'])
        self.assertTrue(datos['imagen'].startswith('http://testserver/'))
        resp = api.patch(f'/api/v1/lugares/{lugar.id}/', {'imagen_miniatura': 'x'}, format='json')
        self.assertEqual(resp.status_code, 403)  # turista: no puede editar (y el campo es de solo lectura)

    def test_comando_genera_miniaturas_que_faltan_y_reduce_originales(self):
        import io
        import os
        from django.core.files.base import ContentFile
        from django.core.management import call_command
        from PIL import Image
        from apps.lugaresturisticos.models import LugarTuristico
        # Dato antiguo: imagen guardada sin pasar por el procesado
        lugar = LugarTuristico.objects.create(nombre='Antiguo', descripcion='d', direccion='x', latitud=2.4, longitud=-76.6)
        lugar.imagen.save('antigua.jpg', ContentFile(self._jpeg(3000, 2000, exif_gps=True)), save=False)
        LugarTuristico.objects.filter(pk=lugar.pk).update(imagen=lugar.imagen.name)
        antigua = lugar.imagen.path

        call_command('optimizar_imagenes', '--simular', stdout=io.StringIO())
        lugar.refresh_from_db()
        self.assertFalse(lugar.imagen_miniatura)

        call_command('optimizar_imagenes', stdout=io.StringIO())
        lugar.refresh_from_db()
        self.assertTrue(lugar.imagen_miniatura)
        self.assertEqual(lugar.imagen.path, antigua)  # sin --originales no toca el original

        call_command('optimizar_imagenes', '--originales', stdout=io.StringIO())
        lugar.refresh_from_db()
        with Image.open(lugar.imagen.path) as normal:
            self.assertEqual(max(normal.size), 1600)
            self.assertNotIn(0x8825, normal.getexif())
        self.assertFalse(os.path.exists(antigua))  # el original grande se borra

    def test_lugares_cercanos_devuelve_urls_absolutas(self):
        from rest_framework.test import APIClient
        from apps.usuarios.models import Usuario
        origen = self._lugar(self._jpeg(900, 600))
        cercano = self._lugar(self._jpeg(900, 600))
        api = APIClient()
        api.force_authenticate(Usuario.objects.create(correo='cerca@example.com'))
        resp = api.get(f'/api/v1/lugares/{origen.id}/lugares-cercanos/')
        self.assertEqual(resp.status_code, 200)  # antes 403: la acción solo la veía un administrador
        datos = resp.data
        self.assertEqual(datos[0]['id'], cercano.id)
        self.assertTrue(datos[0]['imagen'].startswith('http://testserver/media/'))  # antes "/media/..."
        self.assertIn('_mini', datos[0]['imagen_miniatura'])


class AlmacenamientoR2Tests(TestCase):
    """BE-P8: imágenes en Cloudflare R2 en producción; sin él, Railway las pierde en cada despliegue."""

    R2 = {'R2_BUCKET': 'popayan-media', 'R2_ACCOUNT_ID': 'abc123', 'R2_ACCESS_KEY_ID': 'clave',
          'R2_SECRET_ACCESS_KEY': 'secreto-no-mostrar', 'R2_PUBLIC_DOMAIN': 'https://cdn.example.com/'}
    CDN = 'https://cdn.example.com/'

    def test_sin_bucket_no_hay_r2(self):
        from core.almacenamiento import configuracion_r2
        self.assertIsNone(configuracion_r2({}))
        self.assertIsNone(configuracion_r2({'R2_ACCOUNT_ID': 'abc'}))

    def test_configuracion_incompleta_falla_al_arrancar(self):
        from django.core.exceptions import ImproperlyConfigured
        from core.almacenamiento import configuracion_r2
        incompleta = {**self.R2, 'R2_PUBLIC_DOMAIN': ' ', 'R2_ACCESS_KEY_ID': ''}
        with self.assertRaises(ImproperlyConfigured) as error:
            configuracion_r2(incompleta)
        self.assertIn('R2_ACCESS_KEY_ID', str(error.exception))
        self.assertIn('R2_PUBLIC_DOMAIN', str(error.exception))
        self.assertNotIn('secreto-no-mostrar', str(error.exception))
        with self.assertRaises(ImproperlyConfigured):
            configuracion_r2({**self.R2, 'R2_PUBLIC_DOMAIN': 'cdn.example.com/media'})

    def test_opciones_de_r2(self):
        from core.almacenamiento import configuracion_r2
        conf = configuracion_r2(self.R2)
        opciones = conf['OPTIONS']
        self.assertEqual(conf['BACKEND'], 'storages.backends.s3.S3Storage')
        self.assertEqual(opciones['endpoint_url'], 'https://abc123.r2.cloudflarestorage.com')
        self.assertEqual(opciones['custom_domain'], 'cdn.example.com')  # sin https:// ni barra final
        self.assertFalse(opciones['querystring_auth'])  # URLs públicas, sin firma que caduque
        self.assertFalse(opciones['file_overwrite'])  # nunca pisa una imagen existente
        # La URL se construye sin conectarse a R2
        from storages.backends.s3 import S3Storage
        url = S3Storage(**opciones).url('media/imagenes/lugares-turisticos/torre.jpg')
        self.assertEqual(url, self.CDN + 'media/imagenes/lugares-turisticos/torre.jpg')

    def test_railway_usa_r2_solo_con_las_variables(self):
        import importlib
        base = {'DJANGO_SECRET_KEY': 'x'}
        # railway.py exige DJANGO_SECRET_KEY al importarse: el CI no la define en el paso de los tests
        with mock.patch.dict(os.environ, base):
            from core.settings import railway
        try:
            with mock.patch.dict(os.environ, {**base, **self.R2}):
                importlib.reload(railway)
                self.assertEqual(railway.STORAGES['default']['BACKEND'], 'storages.backends.s3.S3Storage')
                self.assertIn('staticfiles', railway.STORAGES)  # los estáticos siguen igual
            with mock.patch.dict(os.environ, base):
                for nombre in self.R2:
                    os.environ.pop(nombre, None)
                importlib.reload(railway)
                self.assertTrue(railway.STORAGES['default']['BACKEND'].endswith('FileSystemStorage'))
        finally:
            with mock.patch.dict(os.environ, base):
                importlib.reload(railway)

    def test_check_deploy_avisa_sin_almacenamiento_de_produccion(self):
        from django.test import override_settings
        from apps.gestiones.checks import almacenamiento_de_imagenes
        self.assertEqual([a.id for a in almacenamiento_de_imagenes(None)], ['gestiones.W001'])
        with override_settings(STORAGES={'default': {'BACKEND': 'storages.backends.s3.S3Storage'},
                                         'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}):
            self.assertEqual(almacenamiento_de_imagenes(None), [])

    def _con_almacenamiento_remoto(self):
        """Almacenamiento sin disco (como R2) que da URLs absolutas de la CDN."""
        from django.core.files.storage import storages
        from django.test import override_settings
        ajuste = override_settings(STORAGES={
            'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage', 'OPTIONS': {'base_url': self.CDN}},
            'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
        })
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        storages._storages.clear()  # el FileField resuelve default_storage de nuevo
        self.addCleanup(storages._storages.clear)

    def test_subir_y_servir_sin_disco_local(self):
        """La subida y la miniatura no usan rutas de disco, y la API entrega la URL de la CDN tal cual."""
        import io
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from rest_framework.test import APIClient
        from apps.lugaresturisticos.models import LugarTuristico
        from apps.usuarios.models import Usuario
        self._con_almacenamiento_remoto()

        salida = io.BytesIO()
        Image.new('RGB', (2000, 1000), (10, 120, 200)).save(salida, format='JPEG')
        lugar = LugarTuristico(nombre='Torre', descripcion='d', direccion='x', latitud=2.44, longitud=-76.6)
        lugar.imagen = SimpleUploadedFile('torre.jpg', salida.getvalue(), content_type='image/jpeg')
        lugar.save()
        self.assertTrue(lugar.imagen_miniatura.name.endswith('_mini.jpg'))
        self.assertTrue(lugar.imagen_miniatura.storage.exists(lugar.imagen_miniatura.name))
        # De verdad sin disco, como R2 (InMemoryStorage da una ruta ficticia que no existe)
        self.assertEqual(type(lugar.imagen.storage._wrapped).__name__, 'InMemoryStorage')
        self.assertFalse(os.path.exists(lugar.imagen.path))

        cliente = APIClient()
        cliente.force_authenticate(Usuario.objects.create(correo='turista@example.com'))
        datos = cliente.get(f'/api/v1/lugares/{lugar.id}/').json()
        self.assertEqual(datos['imagen'], self.CDN + lugar.imagen.name)  # no http://testserver/...
        self.assertEqual(datos['imagen_miniatura'], self.CDN + lugar.imagen_miniatura.name)

    def test_copiar_media_sube_lo_que_falta_y_se_puede_repetir(self):
        import shutil
        import tempfile
        from io import StringIO
        from pathlib import Path
        from django.core.files.storage import default_storage
        from django.core.management import call_command
        from apps.lugaresturisticos.models import LugarTuristico
        self._con_almacenamiento_remoto()

        origen = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, origen, ignore_errors=True)
        (origen / 'media/imagenes/lugares-turisticos').mkdir(parents=True)
        (origen / 'media/imagenes/lugares-turisticos/torre.jpg').write_bytes(b'jpeg-de-prueba')
        LugarTuristico.objects.bulk_create([  # bulk_create: sin save() ni procesado, como datos ya existentes
            LugarTuristico(nombre='A', descripcion='d', direccion='x', latitud=2.4, longitud=-76.6,
                           imagen='media/imagenes/lugares-turisticos/torre.jpg'),
            LugarTuristico(nombre='B', descripcion='d', direccion='x', latitud=2.4, longitud=-76.6,
                           imagen='media/imagenes/lugares-turisticos/no-existe.jpg', estado=False),
        ])

        def ejecutar(*args):
            salida = StringIO()
            call_command('copiar_media', '--origen', str(origen), *args, stdout=salida)
            return salida.getvalue()

        self.assertIn('Se subirían: 1', ejecutar())
        self.assertFalse(default_storage.exists('media/imagenes/lugares-turisticos/torre.jpg'))
        salida = ejecutar('--aplicar')
        self.assertIn('Subidas: 1', salida)
        self.assertIn('falta en disco: media/imagenes/lugares-turisticos/no-existe.jpg', salida)  # incluye retirados
        with default_storage.open('media/imagenes/lugares-turisticos/torre.jpg') as archivo:
            self.assertEqual(archivo.read(), b'jpeg-de-prueba')  # mismo nombre: la BD no cambia
        self.assertIn('Subidas: 0 · ya estaban: 1', ejecutar('--aplicar'))


class EstaticosComprimidosTests(TestCase):
    """BE-P10: en Railway los estáticos van comprimidos y con hash; las páginas no deben dar 500."""

    def test_railway_usa_whitenoise_con_manifiesto(self):
        import importlib
        with mock.patch.dict(os.environ, {'DJANGO_SECRET_KEY': 'x'}):
            from core.settings import railway
            importlib.reload(railway)
        self.assertEqual(railway.STORAGES['staticfiles']['BACKEND'],
                         'whitenoise.storage.CompressedManifestStaticFilesStorage')

    def test_tras_collectstatic_el_admin_y_las_paginas_responden(self):
        import shutil
        import tempfile
        from io import StringIO
        from django.core.files.storage import storages
        from django.core.management import call_command
        from django.test import override_settings
        destino = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, destino, ignore_errors=True)
        with override_settings(STATIC_ROOT=destino, STORAGES={
                'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'}}):
            storages._storages.clear()
            try:
                call_command('collectstatic', '--noinput', stdout=StringIO())
                html = self.client.get('/admin/login/').content.decode()
                # CSS del admin con hash en el nombre (caché larga segura) y versión comprimida generada
                self.assertRegex(html, r'/static/admin/css/base\.[0-9a-f]{12}\.css')
                self.assertTrue(any(n.endswith('.css.gz') for _, _, ns in os.walk(destino) for n in ns))
                for url in ('/legal/privacidad/', '/legal/cookies/', '/health/'):
                    self.assertEqual(self.client.get(url).status_code, 200, url)
            finally:
                storages._storages.clear()


class EsquemaApiTests(TestCase):
    """BE-P4: /api/docs/ se genera sin avisos (vistas con tipo y get_queryset sin usuario)."""

    def test_esquema_sin_avisos(self):
        import tempfile
        from io import StringIO
        from django.core.management import call_command
        with tempfile.TemporaryDirectory() as tmp:
            call_command('spectacular', '--fail-on-warn', '--file', os.path.join(tmp, 'schema.yml'),
                         stdout=StringIO(), stderr=StringIO())
            with open(os.path.join(tmp, 'schema.yml'), encoding='utf-8') as f:
                esquema = f.read()
        for ruta in ('/api/v1/explorar/', '/api/v1/mapa/pines/', '/api/v1/buscar/', '/api/v1/configuracion/'):
            self.assertIn(ruta + ':', esquema)


class GaleriaFotosTests(TestCase):
    """Varias fotos por lugar, restaurante, alojamiento y evento (core/galeria.py): se procesan como la
    portada, el detalle las devuelve en orden y sus archivos se borran con la foto o con la entidad."""

    MEMORIA = {
        'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    }

    def setUp(self):
        from django.core.cache import cache
        from django.test import override_settings
        cache.clear()
        ajuste = override_settings(STORAGES=self.MEMORIA)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        from rest_framework.test import APIClient
        from apps.usuarios.models import Usuario
        self.turista = Usuario.objects.create_user(correo='turista@example.com', password='Clave-Segura-123')
        self.api = APIClient()
        self.api.force_authenticate(self.turista)

    @staticmethod
    def _jpeg(ancho=2400, alto=1600, exif_gps=False):
        import io
        from PIL import Image
        imagen = Image.new('RGB', (ancho, alto), (30, 90, 160))
        exif = Image.Exif()
        if exif_gps:
            exif[0x8825] = {2: (2.0, 26.0, 30.0), 4: (76.0, 36.0, 22.0)}
        salida = io.BytesIO()
        imagen.save(salida, format='JPEG', exif=exif)
        return salida.getvalue()

    def _archivo(self, nombre='foto.jpg', **kwargs):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return SimpleUploadedFile(nombre, self._jpeg(**kwargs), content_type='image/jpeg')

    def _entidades(self):
        from apps.alojamientos.models import Alojamiento
        from apps.eventos.models import Evento
        from datetime import timedelta
        from django.utils import timezone
        from apps.restaurantes.models import Restaurante
        ahora = timezone.now()
        return {
            'restaurantes': Restaurante.objects.create(nombre='La Cosecha', direccion='x', latitud=2.4, longitud=-76.6),
            'alojamientos': Alojamiento.objects.create(nombre='Casa Mosquera', descripcion='d', direccion='x',
                                                       latitud=2.4, longitud=-76.6, precio=100000),
            'eventos': Evento.objects.create(nombre='Semana Santa', descripcion='d', direccion='x', latitud=2.4,
                                             longitud=-76.6, fecha_inicio=ahora + timedelta(days=1),
                                             fecha_fin=ahora + timedelta(days=2)),
        }

    def test_la_foto_se_reduce_pierde_el_gps_y_tiene_miniatura(self):
        from PIL import Image
        from core.galeria import anadir_fotos
        restaurante = self._entidades()['restaurantes']
        foto, = anadir_fotos(restaurante, [self._archivo(exif_gps=True)])
        with foto.imagen.open('rb') as f:
            imagen = Image.open(f)
            self.assertLessEqual(max(imagen.size), 1600)
            self.assertNotIn(0x8825, imagen.getexif())
        with foto.imagen_miniatura.open('rb') as f:
            self.assertLessEqual(max(Image.open(f).size), 640)
        self.assertIn('/galeria/', foto.imagen.name)

    def test_el_detalle_devuelve_las_fotos_en_orden_y_el_listado_no(self):
        from core.galeria import anadir_fotos
        for ruta, entidad in self._entidades().items():
            with self.subTest(ruta=ruta):
                primera, segunda = anadir_fotos(entidad, [self._archivo('a.jpg'), self._archivo('b.jpg')])
                self.assertEqual((primera.orden, segunda.orden), (1, 2))
                # Se reordenan en el admin: la segunda pasa delante
                segunda.orden = 0
                segunda.save(update_fields=['orden'])

                datos = self.api.get(f'/api/v1/{ruta}/{entidad.id}/').json()
                self.assertEqual([f['id'] for f in datos['imagenes']], [segunda.id, primera.id])
                foto = datos['imagenes'][0]
                self.assertTrue(foto['url'].startswith('http://testserver/'), foto)
                self.assertTrue(foto['miniatura'].startswith('http://testserver/'), foto)
                self.assertNotEqual(foto['url'], foto['miniatura'])

                listado = self.api.get(f'/api/v1/{ruta}/').json()
                elementos = listado.get('results', listado)
                self.assertTrue(elementos)
                self.assertNotIn('imagenes', elementos[0])

    def test_sin_fotos_el_detalle_da_una_lista_vacia(self):
        entidad = self._entidades()['alojamientos']
        self.assertEqual(self.api.get(f'/api/v1/alojamientos/{entidad.id}/').json()['imagenes'], [])

    def test_borrar_la_foto_o_la_entidad_borra_los_archivos(self):
        from django.core.files.storage import default_storage
        from core.galeria import anadir_fotos
        entidades = self._entidades()
        foto, = anadir_fotos(entidades['eventos'], [self._archivo()])
        nombres = [foto.imagen.name, foto.imagen_miniatura.name]
        self.assertTrue(all(default_storage.exists(n) for n in nombres))
        with self.captureOnCommitCallbacks(execute=True):
            foto.delete()
        self.assertFalse(any(default_storage.exists(n) for n in nombres))

        otra, = anadir_fotos(entidades['restaurantes'], [self._archivo()])
        nombre = otra.imagen.name
        with self.captureOnCommitCallbacks(execute=True):
            entidades['restaurantes'].delete()  # CASCADE
        self.assertFalse(default_storage.exists(nombre))

    def test_lugar_fotos_antiguas_por_enlace_y_nuevas_subidas(self):
        from apps.lugaresturisticos.models import ImagenLugar, LugarTuristico
        from core.galeria import anadir_fotos
        lugar = LugarTuristico.objects.create(nombre='Puente', descripcion='d', direccion='x', latitud=2.4, longitud=-76.6)
        ImagenLugar.objects.create(lugar=lugar, url='https://fotos.example/puente.jpg', orden=1)
        anadir_fotos(lugar, [self._archivo()])
        fotos = self.api.get(f'/api/v1/lugares/{lugar.id}/imagenes/').json()
        self.assertEqual(len(fotos), 2)
        self.assertEqual(fotos[0]['url'], 'https://fotos.example/puente.jpg')
        self.assertIsNone(fotos[0]['miniatura'])
        self.assertTrue(fotos[1]['url'].startswith('http://testserver/'), fotos[1])
        self.assertTrue(fotos[1]['miniatura'].startswith('http://testserver/'), fotos[1])
        self.assertEqual(fotos[1]['orden'], 2)  # se añade al final

    def test_por_la_api_una_foto_de_lugar_necesita_enlace(self):
        from apps.lugaresturisticos.models import LugarTuristico
        from apps.usuarios.models import Usuario
        lugar = LugarTuristico.objects.create(nombre='Morro', descripcion='d', direccion='x', latitud=2.4, longitud=-76.6)
        admin = Usuario.objects.create_superuser(correo='admin@example.com', password='Clave-Segura-123')
        from rest_framework.test import APIClient
        api = APIClient()
        api.force_authenticate(admin)
        self.assertEqual(api.post(f'/api/v1/lugares/{lugar.id}/imagenes/', {'orden': 1}, format='json').status_code, 400)
        self.assertEqual(api.post(f'/api/v1/lugares/{lugar.id}/imagenes/',
                                  {'url': 'https://fotos.example/morro.jpg'}, format='json').status_code, 201)

    def test_campo_de_varias_fotos(self):
        from django import forms
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.galeria import MAX_FOTOS_POR_SUBIDA, CampoVariasImagenes
        campo = CampoVariasImagenes()
        self.assertEqual(campo.clean([]), [])
        self.assertEqual(len(campo.clean([self._archivo('a.jpg'), self._archivo('b.jpg')])), 2)
        with self.assertRaises(forms.ValidationError):
            campo.clean([SimpleUploadedFile('virus.jpg', b'no soy una imagen', content_type='image/jpeg')])
        with self.assertRaises(forms.ValidationError):
            campo.clean([self._archivo(f'{i}.jpg', ancho=10, alto=10) for i in range(MAX_FOTOS_POR_SUBIDA + 1)])

    def test_admin_sube_varias_fotos_a_la_vez(self):
        from django.contrib import admin
        from django.test import RequestFactory
        from apps.alojamientos.models import Alojamiento
        alojamiento = self._entidades()['alojamientos']
        modelo_admin = admin.site._registry[Alojamiento]
        from apps.usuarios.models import Usuario
        peticion = RequestFactory().get('/')
        peticion.user = Usuario.objects.create_superuser(correo='admin@example.com', password='Clave-Segura-123')
        formulario = modelo_admin.get_form(peticion, alojamiento)
        self.assertIn('fotos_nuevas', formulario.base_fields)
        self.assertTrue(formulario(instance=alojamiento).is_multipart())

        class FormularioGuardado:
            instance = alojamiento
            cleaned_data = {'fotos_nuevas': [self._archivo('a.jpg'), self._archivo('b.jpg'), self._archivo('c.jpg')]}

            def save_m2m(self):
                pass

        modelo_admin.save_related(peticion, FormularioGuardado(), [], change=True)
        self.assertEqual(list(alojamiento.imagenes.values_list('orden', flat=True)), [1, 2, 3])

        # La página del admin se abre con el campo de selección múltiple y la lista de fotos con su vista previa
        self.client.force_login(peticion.user)
        pagina = self.client.get(f'/admin/alojamientos/alojamiento/{alojamiento.id}/change/')
        self.assertEqual(pagina.status_code, 200)
        html = pagina.content.decode()
        self.assertIn('name="fotos_nuevas"', html)
        self.assertIn('multiple', html[html.index('name="fotos_nuevas"') - 200:html.index('name="fotos_nuevas"') + 200])
        self.assertIn('enctype="multipart/form-data"', html)
        self.assertEqual(html.count('style="height:64px'), 3)  # vista previa de cada foto
