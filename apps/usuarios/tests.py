from django.core.cache import cache
from django.conf import settings
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.usuarios.api.throttles import LoginLockout
from apps.usuarios.models import Usuario

LOGIN_URL = '/api/v1/auth/login/'
REGISTRO_URL = '/api/v1/auth/registro/'


class LoginLockoutTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.usuario = Usuario(correo='ana@example.com', nombre='Ana', apellido='P')
        self.usuario.set_password('ClaveCorrecta123')
        self.usuario.save()

    def _login(self, password, correo='ana@example.com', ip='10.0.0.1'):
        return self.client.post(LOGIN_URL, {'correo': correo, 'password': password},
                                format='json', REMOTE_ADDR=ip)

    def test_login_correcto_devuelve_tokens(self):
        resp = self._login('ClaveCorrecta123')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('access', resp.data)

    def test_cuenta_se_bloquea_tras_5_fallos_desde_la_misma_ip(self):
        for _ in range(LoginLockout.MAX_FALLOS_CUENTA_IP):
            self.assertEqual(self._login('mala').status_code, status.HTTP_401_UNAUTHORIZED)

        # Ni siquiera la contraseña correcta entra mientras dura el bloqueo
        resp = self._login('ClaveCorrecta123')
        self.assertEqual(resp.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(resp['Retry-After'], str(LoginLockout.BLOQUEO_SEGUNDOS))

    def test_bloqueo_desde_una_ip_no_afecta_a_otra_ip(self):
        for _ in range(LoginLockout.MAX_FALLOS_CUENTA_IP):
            self._login('mala', ip='10.0.0.1')
        self.assertEqual(self._login('ClaveCorrecta123', ip='10.0.0.2').status_code, status.HTTP_200_OK)

    def test_login_exitoso_reinicia_el_contador(self):
        for _ in range(LoginLockout.MAX_FALLOS_CUENTA_IP - 1):
            self._login('mala')
        self.assertEqual(self._login('ClaveCorrecta123').status_code, status.HTTP_200_OK)
        for _ in range(LoginLockout.MAX_FALLOS_CUENTA_IP - 1):
            self._login('mala')
        self.assertEqual(self._login('ClaveCorrecta123').status_code, status.HTTP_200_OK)

    def test_cuenta_inexistente_se_comporta_igual(self):
        """No se debe poder saber si un correo existe mirando las respuestas."""
        for _ in range(LoginLockout.MAX_FALLOS_CUENTA_IP):
            self.assertEqual(self._login('x', correo='nadie@example.com').status_code,
                             status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self._login('x', correo='nadie@example.com').status_code,
                         status.HTTP_429_TOO_MANY_REQUESTS)

    def test_correo_no_distingue_mayusculas_para_el_bloqueo(self):
        for _ in range(LoginLockout.MAX_FALLOS_CUENTA_IP):
            self._login('mala', correo='ANA@example.com')
        self.assertEqual(self._login('ClaveCorrecta123').status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_ataque_distribuido_bloquea_la_cuenta_globalmente(self):
        for i in range(LoginLockout.MAX_FALLOS_CUENTA):
            self._login('mala', ip=f'10.1.{i // 250}.{i % 250}')
        self.assertEqual(self._login('ClaveCorrecta123', ip='10.9.9.9').status_code,
                         status.HTTP_429_TOO_MANY_REQUESTS)

    def test_peticion_mal_formada_no_cuenta_como_fallo(self):
        for _ in range(LoginLockout.MAX_FALLOS_CUENTA_IP + 1):
            resp = self.client.post(LOGIN_URL, {'correo': 'ana@example.com'}, format='json',
                                    REMOTE_ADDR='10.0.0.1')
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._login('ClaveCorrecta123').status_code, status.HTTP_200_OK)


class AuthRateLimitTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_login_limitado_por_ip(self):
        # DRF fija las tasas al importar, así que se usa la configurada en settings
        limite = int(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['login'].split('/')[0])
        codigos = [
            # Correos distintos: así no salta el bloqueo por cuenta, solo el límite por IP
            self.client.post(LOGIN_URL, {'correo': f'u{i}@example.com', 'password': 'x'},
                             format='json', REMOTE_ADDR='10.0.0.5').status_code
            for i in range(limite + 1)
        ]
        self.assertEqual(codigos[:limite], [status.HTTP_401_UNAUTHORIZED] * limite)
        self.assertEqual(codigos[limite], status.HTTP_429_TOO_MANY_REQUESTS)

        # Otra IP no se ve afectada
        resp = self.client.post(LOGIN_URL, {'correo': 'z@example.com', 'password': 'x'},
                                format='json', REMOTE_ADDR='10.0.0.6')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_registro_limitado_por_ip(self):
        codigos = [
            self.client.post(REGISTRO_URL, {'correo': f'nuevo{i}@example.com', 'password': 'Clave12345', 'acepta_politica': True},
                             format='json', REMOTE_ADDR='10.0.0.7').status_code
            for i in range(6)
        ]
        self.assertEqual(codigos[:5], [status.HTTP_201_CREATED] * 5)
        self.assertEqual(codigos[5], status.HTTP_429_TOO_MANY_REQUESTS)


class EliminarCuentaTests(APITestCase):
    """DELETE /me/ borra de verdad la cuenta y sus datos (antes solo la desactivaba)."""

    def setUp(self):
        from django.contrib.contenttypes.models import ContentType
        from apps.gestiones.models import Favorito, ValoracionComentario
        from apps.historial.models import HistorialNavegacion
        from apps.lugaresturisticos.models import LugarTuristico

        cache.clear()
        self.usuario = Usuario(correo='borrar@example.com', nombre='B')
        self.usuario.set_password('ClaveCorrecta123')
        self.usuario.save()
        otro = Usuario.objects.create(correo='otro@example.com')
        self.lugar = LugarTuristico.objects.create(nombre='L', descripcion='d', direccion='x', latitud=2.4, longitud=-76.6)
        ct = ContentType.objects.get_for_model(LugarTuristico)
        Favorito.objects.create(usuario=self.usuario, content_type=ct, object_id=self.lugar.id)
        HistorialNavegacion.objects.create(usuario=self.usuario, content_type=ct, object_id=self.lugar.id)
        ValoracionComentario.objects.create(usuario=self.usuario, content_type=ct, object_id=self.lugar.id, valoracion=1)
        ValoracionComentario.objects.create(usuario=otro, content_type=ct, object_id=self.lugar.id, valoracion=5)
        self.client.force_authenticate(self.usuario)

    def test_borra_cuenta_y_datos_asociados(self):
        from apps.gestiones.models import Favorito, ValoracionComentario
        from apps.historial.models import HistorialNavegacion

        resp = self.client.delete('/api/v1/me/')
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Usuario.objects.filter(correo='borrar@example.com').exists())
        self.assertEqual(Favorito.objects.count(), 0)
        self.assertEqual(HistorialNavegacion.objects.count(), 0)
        # Su reseña desaparece (no queda huérfana) y la del otro usuario se conserva
        self.assertEqual(list(ValoracionComentario.objects.values_list('valoracion', flat=True)), [5])

    def test_recalcula_la_valoracion_media_del_lugar(self):
        self.lugar.refresh_from_db()
        self.assertEqual(self.lugar.rating_avg, 3.0)
        self.client.delete('/api/v1/me/')
        self.lugar.refresh_from_db()
        self.assertEqual(self.lugar.rating_avg, 5.0)
        self.assertEqual(self.lugar.rating_count, 1)

    def test_el_correo_queda_libre_para_registrarse(self):
        self.client.delete('/api/v1/me/')
        self.client.force_authenticate(None)
        resp = self.client.post(REGISTRO_URL, {
            'correo': 'borrar@example.com', 'password': 'OtraClave12345', 'nombre': 'B', 'apellido': 'C',
            'acepta_politica': True,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)


class ConsentimientoRegistroTests(APITestCase):
    """Ley 1581: autorización previa y expresa, con prueba conservada."""

    def setUp(self):
        cache.clear()

    def _registro(self, **extra):
        datos = {'correo': 'c@example.com', 'password': 'Clave12345', **extra}
        return self.client.post(REGISTRO_URL, datos, format='json')

    def test_sin_aceptar_la_politica_no_se_crea_la_cuenta(self):
        for extra in ({}, {'acepta_politica': False}):
            with self.subTest(extra=extra):
                resp = self._registro(**extra)
                self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('acepta_politica', resp.json())
        self.assertFalse(Usuario.objects.filter(correo='c@example.com').exists())

    def test_guarda_prueba_de_la_aceptacion(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {'LEGAL_VIGENCIA': '1 de enero de 2027'}):
            resp = self._registro(acepta_politica=True)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.content)
        usuario = Usuario.objects.get(correo='c@example.com')
        self.assertIsNotNone(usuario.politica_aceptada_en)
        self.assertEqual(usuario.politica_version, '1 de enero de 2027')
        # El titular puede consultar su prueba de autorización en /me/
        self.client.force_authenticate(usuario)
        self.assertEqual(self.client.get('/api/v1/me/').json()['politica_version'], '1 de enero de 2027')

    def test_no_se_puede_falsear_la_fecha_de_aceptacion(self):
        resp = self._registro(acepta_politica=True, politica_aceptada_en='2000-01-01T00:00:00Z',
                              politica_version='falsa')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        usuario = Usuario.objects.get(correo='c@example.com')
        self.assertNotEqual(usuario.politica_version, 'falsa')
        self.assertGreater(usuario.politica_aceptada_en.year, 2000)


class RecuperarContrasenaTests(APITestCase):
    """POST /auth/forgot-password/ + página /cuenta/restablecer/ (antes: ruta inexistente y
    un borrador que respondía 404 'Correo no registrado', lo que revelaba qué correos existen)."""
    URL = '/api/v1/auth/forgot-password/'

    def setUp(self):
        import re
        from django.core import mail
        self.re, self.mail = re, mail
        cache.clear()
        self.usuario = Usuario(correo='ana@example.com', nombre='Ana')
        self.usuario.set_password('ClaveAntigua123')
        self.usuario.save()

    def _pedir(self, correo, ip='10.0.0.1'):
        return self.client.post(self.URL, {'correo': correo}, format='json', REMOTE_ADDR=ip)

    def _enlace(self):
        cuerpo = self.mail.outbox[-1].body
        return self.re.search(r'https?://testserver(/cuenta/restablecer/[^/\s]+/[^/\s]+/)', cuerpo).group(1)

    def test_correo_registrado_recibe_enlace(self):
        resp = self._pedir('ANA@example.com')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(self.mail.outbox), 1)
        self.assertEqual(self.mail.outbox[0].to, ['ana@example.com'])
        self.assertIn('/cuenta/restablecer/', self.mail.outbox[0].body)

    def test_no_revela_si_el_correo_existe(self):
        existe = self._pedir('ana@example.com')
        no_existe = self._pedir('nadie@example.com')
        self.assertEqual(existe.status_code, no_existe.status_code)
        self.assertEqual(existe.data, no_existe.data)
        self.assertEqual(len(self.mail.outbox), 1)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='')
    def test_sin_servidor_de_correo_responde_503_igual_para_todos(self):
        """RISK-010: antes respondía 'recibirás un enlace' y no llegaba nada."""
        with self.assertLogs('seguridad', level='ERROR') as registro:
            existe = self._pedir('ana@example.com')
            no_existe = self._pedir('nadie@example.com', ip='10.0.0.2')
        self.assertEqual(existe.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual((existe.status_code, existe.data), (no_existe.status_code, no_existe.data))
        self.assertIn('no está disponible', existe.data['detail'])
        self.assertEqual(len(self.mail.outbox), 0)
        self.assertNotIn('ana@example.com', ' '.join(registro.output))  # nunca el correo en el log
        # El aviso de check --deploy usa la misma comprobación
        from apps.usuarios.checks import correo_configurado
        self.assertEqual([a.id for a in correo_configurado(None)], ['usuarios.W001'])

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='smtp.example.com')
    def test_con_servidor_un_fallo_de_envio_no_revela_la_cuenta(self):
        from unittest import mock
        from apps.usuarios.checks import correo_configurado
        self.assertEqual(correo_configurado(None), [])
        with mock.patch('django.core.mail.backends.smtp.EmailBackend.send_messages',
                        side_effect=OSError('sin conexión')), self.assertLogs('django.contrib.auth', 'ERROR'):
            existe = self._pedir('ana@example.com')
        no_existe = self._pedir('nadie@example.com', ip='10.0.0.2')
        self.assertEqual((existe.status_code, existe.data), (no_existe.status_code, no_existe.data))
        self.assertEqual(existe.status_code, status.HTTP_200_OK)

    def test_cuenta_desactivada_no_recibe_correo(self):
        self.usuario.is_active = False
        self.usuario.save()
        self.assertEqual(self._pedir('ana@example.com').status_code, status.HTTP_200_OK)
        self.assertEqual(len(self.mail.outbox), 0)

    def test_correo_mal_formado_da_400(self):
        self.assertEqual(self._pedir('no-es-un-correo').status_code, status.HTTP_400_BAD_REQUEST)

    def test_limite_de_correos_por_cuenta_aunque_cambie_la_ip(self):
        from apps.usuarios.api.password_reset import MAX_CORREOS_POR_CUENTA
        for i in range(MAX_CORREOS_POR_CUENTA + 2):
            self.assertEqual(self._pedir('ana@example.com', ip=f'10.0.1.{i}').status_code, status.HTTP_200_OK)
        self.assertEqual(len(self.mail.outbox), MAX_CORREOS_POR_CUENTA)

    def test_limitado_por_ip(self):
        from rest_framework.settings import api_settings
        limite = int(api_settings.DEFAULT_THROTTLE_RATES['recuperar'].split('/')[0])
        codigos = [self._pedir(f'x{i}@example.com', ip='10.0.0.9').status_code for i in range(limite + 1)]
        self.assertEqual(codigos[-1], status.HTTP_429_TOO_MANY_REQUESTS)

    def test_enlace_permite_cambiar_la_contrasena_una_sola_vez(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
        refresh = RefreshToken.for_user(self.usuario)  # sesión abierta en la app

        self._pedir('ana@example.com')
        enlace = self._enlace()
        resp = self.client.get(enlace)  # Django guarda el token en sesión y redirige
        self.assertEqual(resp.status_code, 302)
        formulario = resp['Location']
        self.assertTrue(self.client.get(formulario).context['validlink'])

        resp = self.client.post(formulario, {'new_password1': 'NuevaClave!2027', 'new_password2': 'NuevaClave!2027'})
        self.assertRedirects(resp, '/cuenta/restablecer/listo/')
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('NuevaClave!2027'))
        # Las sesiones abiertas en la app quedan cerradas
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=refresh['jti']).exists())
        # El mismo enlace ya no sirve
        self.client.cookies.clear()
        resp = self.client.get(enlace, follow=True)
        self.assertFalse(resp.context['validlink'])

    def test_contrasena_debil_rechazada_en_espanol(self):
        self._pedir('ana@example.com')
        formulario = self.client.get(self._enlace())['Location']
        resp = self.client.post(formulario, {'new_password1': '12345678', 'new_password2': '12345678'})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['form'].errors)
        self.assertIn('completamente numérica', resp.content.decode())
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('ClaveAntigua123'))

    def test_correo_y_pagina_en_el_idioma_de_la_app(self):
        # BE-P6: la app envía Accept-Language; el enlace lleva ?lang= y la página lo recuerda en la
        # sesión aunque Django redirija a otra URL
        self.client.post(self.URL, {'correo': 'ana@example.com'}, format='json', HTTP_ACCEPT_LANGUAGE='en-GB')
        correo = self.mail.outbox[-1]
        self.assertIn('Create a new password', correo.subject)
        self.assertIn('Hello Ana', correo.body)
        enlace = self.re.search(r'https?://testserver(/cuenta/restablecer/\S+)', correo.body).group(1)
        self.assertTrue(enlace.endswith('/?lang=en'))
        formulario = self.client.get(enlace)['Location']
        self.assertNotIn('lang=', formulario)
        resp = self.client.get(formulario)
        self.assertContains(resp, 'Create a new password')
        self.assertContains(resp, '<html lang="en">')
        # Los errores de Django también en inglés
        resp = self.client.post(formulario, {'new_password1': '12345678', 'new_password2': '12345678'})
        self.assertContains(resp, 'entirely numeric')
        resp = self.client.post(formulario, {'new_password1': 'NuevaClave!2027', 'new_password2': 'NuevaClave!2027'},
                                follow=True)
        self.assertContains(resp, 'Password updated')

    def test_correo_en_frances(self):
        self.client.post(self.URL, {'correo': 'ana@example.com'}, format='json', HTTP_ACCEPT_LANGUAGE='fr-CA,fr;q=0.9')
        self.assertIn('Bonjour Ana', self.mail.outbox[-1].body)
        self.assertIn('?lang=fr', self.mail.outbox[-1].body)

    def test_enlace_manipulado_no_es_valido(self):
        resp = self.client.get('/cuenta/restablecer/MQ/abc-123/', follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['validlink'])


class CorreoSinMayusculasTests(APITestCase):
    """Ana@x.com y ana@x.com son la misma cuenta (antes se podían registrar las dos)."""

    def setUp(self):
        cache.clear()

    def _registrar(self, correo):
        return self.client.post(REGISTRO_URL, {'correo': correo, 'password': 'Popayan-Segura-2027',
                                               'acepta_politica': True}, format='json')

    def test_registro_guarda_en_minusculas_y_rechaza_la_variante(self):
        self.assertEqual(self._registrar('  Ana@Example.COM ').status_code, status.HTTP_201_CREATED)
        self.assertTrue(Usuario.objects.filter(correo='ana@example.com').exists())
        repetido = self._registrar('ana@example.com')
        self.assertEqual(repetido.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('correo', repetido.data)  # la app lo traduce a "correo ya registrado"
        self.assertEqual(Usuario.objects.count(), 1)

    def test_login_sin_distinguir_mayusculas(self):
        self._registrar('ana@example.com')
        resp = self.client.post(LOGIN_URL, {'correo': 'ANA@Example.com', 'password': 'Popayan-Segura-2027'},
                                format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('access', resp.data)

    def test_cambiar_correo_a_uno_ocupado_con_otras_mayusculas_es_400(self):
        self._registrar('ana@example.com')
        luis = Usuario.objects.create(correo='luis@example.com')
        luis.set_password('Popayan-Segura-2027')
        luis.save()
        self.client.force_authenticate(luis)
        resp = self.client.patch('/api/v1/me/', {'correo': 'ANA@example.com',
                                                  'password_actual': 'Popayan-Segura-2027'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('correo', resp.data)

    def test_mismo_correo_con_otras_mayusculas_no_pide_contrasena(self):
        usuario = Usuario.objects.create(correo='Ana@Example.com')
        self.assertEqual(usuario.correo, 'ana@example.com')  # save() normaliza (también el admin)
        self.client.force_authenticate(usuario)
        resp = self.client.patch('/api/v1/me/', {'correo': 'ANA@example.com', 'nombre': 'Ana'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_la_base_de_datos_rechaza_duplicados_que_esquiven_save(self):
        from django.db import IntegrityError, transaction
        Usuario.objects.create(correo='ana@example.com')
        otro = Usuario.objects.create(correo='otra@example.com')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Usuario.objects.filter(pk=otro.pk).update(correo='ANA@example.com')


class MigracionCorreosTests(APITestCase):
    """Migración 0005: los tests no ejecutan migraciones, así que se prueba su función."""

    def _migracion(self):
        import importlib
        return importlib.import_module('apps.usuarios.migrations.0005_correo_sin_mayusculas')

    def test_normaliza_los_correos_existentes(self):
        from django.apps import apps
        u = Usuario.objects.create(correo='x@example.com')
        Usuario.objects.filter(pk=u.pk).update(correo='Mixto@Example.COM')  # dato antiguo
        self._migracion().normalizar_correos(apps, None)
        u.refresh_from_db()
        self.assertEqual(u.correo, 'mixto@example.com')

    def test_se_detiene_si_hay_cuentas_que_solo_difieren_en_mayusculas(self):
        from unittest import mock
        modelo = mock.Mock()
        modelo.objects.values_list.return_value = [(1, 'Ana@x.com'), (2, 'ana@x.com'), (3, 'luis@x.com')]
        apps_falsas = mock.Mock(get_model=mock.Mock(return_value=modelo))
        with self.assertRaises(RuntimeError) as error:
            self._migracion().normalizar_correos(apps_falsas, None)
        self.assertIn('[1, 2]', str(error.exception))
        self.assertNotIn('ana@x.com', str(error.exception).lower())  # ids, nunca correos
        modelo.objects.filter.assert_not_called()  # no toca nada


class ReaplicarBorradosTests(APITestCase):
    """
    `reaplicar_borrados` (paso 6 del plan de recuperación): tras restaurar una copia, vuelve a borrar las
    cuentas eliminadas después de ella. En el simulacro del 2026-12-19 la cuenta borrada resucitaba.
    """
    COPIA = '2026-12-19T18:00:00Z'

    def setUp(self):
        from datetime import datetime, timezone as tz
        from django.contrib.contenttypes.models import ContentType
        from apps.gestiones.models import ValoracionComentario
        from apps.lugaresturisticos.models import LugarTuristico

        cache.clear()
        self.antes = datetime(2026, 12, 19, 17, 0, tzinfo=tz.utc)
        self.resucitada = Usuario.objects.create(correo='resucitada@example.com')
        self.otra = Usuario.objects.create(correo='otra@example.com')
        Usuario.objects.filter(pk__in=[self.resucitada.pk, self.otra.pk]).update(fecha_creacion=self.antes)
        self.lugar = LugarTuristico.objects.create(nombre='L', descripcion='d', direccion='x', latitud=2.4, longitud=-76.6)
        ct = ContentType.objects.get_for_model(LugarTuristico)
        ValoracionComentario.objects.create(usuario=self.resucitada, content_type=ct, object_id=self.lugar.id, valoracion=1)
        ValoracionComentario.objects.create(usuario=self.otra, content_type=ct, object_id=self.lugar.id, valoracion=5)

    @staticmethod
    def _linea(usuario_id, ts='2026-12-19T18:30:00.000+00:00', evento='cuenta_eliminada'):
        import json
        return json.dumps({'ts': ts, 'nivel': 'INFO', 'logger': 'seguridad', 'mensaje': evento,
                           'request_id': 'x', 'evento': evento, 'usuario_id': usuario_id})

    def _log(self, *lineas):
        import os, tempfile
        archivo = tempfile.NamedTemporaryFile('w', suffix='.log', delete=False, encoding='utf-8')
        archivo.write('\n'.join(lineas) + '\n')
        archivo.close()
        self.addCleanup(os.remove, archivo.name)
        return archivo.name

    def _ejecutar(self, *args):
        from io import StringIO
        from django.core.management import call_command
        salida = StringIO()
        call_command('reaplicar_borrados', '--desde', self.COPIA, *args, stdout=salida)
        return salida.getvalue()

    def test_sin_aplicar_solo_muestra(self):
        salida = self._ejecutar('--log', self._log(self._linea(self.resucitada.pk)))
        self.assertIn('se borraría', salida)
        self.assertTrue(Usuario.objects.filter(pk=self.resucitada.pk).exists())

    def test_aplicar_borra_como_delete_me(self):
        from apps.gestiones.models import ValoracionComentario
        self.lugar.refresh_from_db()
        self.assertEqual(self.lugar.rating_avg, 3.0)

        salida = self._ejecutar('--log', self._log(self._linea(self.resucitada.pk)), '--aplicar')

        self.assertIn('borrada (1 reseña(s))', salida)
        self.assertFalse(Usuario.objects.filter(pk=self.resucitada.pk).exists())
        self.assertTrue(Usuario.objects.filter(pk=self.otra.pk).exists())
        # Su reseña no queda huérfana (el admin la dejaría con usuario NULL) y la media se recalcula
        self.assertEqual(list(ValoracionComentario.objects.values_list('valoracion', flat=True)), [5])
        self.lugar.refresh_from_db()
        self.assertEqual((self.lugar.rating_avg, self.lugar.rating_count), (5.0, 1))
        self.assertNotIn('resucitada@example.com', salida)  # solo ids, nunca correos

    def test_ignora_borrados_anteriores_a_la_copia(self):
        # Borrada antes de la copia: la copia ya no la tiene; si está, es otra cuenta
        log = self._log(self._linea(self.resucitada.pk, ts='2026-12-19T17:59:59.000+00:00'))
        self._ejecutar('--log', log, '--aplicar')
        self.assertTrue(Usuario.objects.filter(pk=self.resucitada.pk).exists())

    def test_conserva_una_cuenta_nueva_que_reutiliza_el_id(self):
        # Tras restaurar, las secuencias vuelven a las de la copia: un registro nuevo puede recibir el id
        # de una cuenta creada y borrada después de la copia. A esa cuenta nueva no se la toca.
        nueva = Usuario.objects.create(correo='nueva@example.com')  # fecha_creacion = ahora, posterior
        salida = self._ejecutar('--log', self._log(self._linea(nueva.pk)), '--aplicar')
        self.assertIn('SE CONSERVA', salida)
        self.assertTrue(Usuario.objects.filter(pk=nueva.pk).exists())

    def test_formatos_de_railway_y_lineas_ajenas(self):
        import json
        railway = json.dumps({'message': self._linea(self.resucitada.pk), 'severity': 'info'})
        log = self._log(
            'texto cualquiera',
            '{"no": "es un evento"}',
            railway,
            f'2026-12-19 13:30:00 {self._linea(self.otra.pk)}',  # con prefijo de fecha
            self._linea(self.otra.pk, evento='login_fallido'),
            '{"evento": "cuenta_eliminada", "usuario_id": 99}',  # sin ts: se avisa
        )
        salida = self._ejecutar('--log', log, '--aplicar')
        self.assertFalse(Usuario.objects.filter(pk__in=[self.resucitada.pk, self.otra.pk]).exists())
        self.assertIn('1 línea(s)', salida)

    def test_se_puede_repetir_y_acepta_ids_a_mano(self):
        self._ejecutar('--ids', str(self.resucitada.pk), '--aplicar')
        salida = self._ejecutar('--ids', str(self.resucitada.pk), '--aplicar')
        self.assertIn('no está en la BD', salida)
        self.assertTrue(Usuario.objects.filter(pk=self.otra.pk).exists())

    def test_errores_de_uso(self):
        from io import StringIO
        from django.core.management import CommandError, call_command
        with self.assertRaises(CommandError):
            call_command('reaplicar_borrados', '--desde', 'ayer', '--ids', '1', stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('reaplicar_borrados', '--desde', self.COPIA, stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('reaplicar_borrados', '--desde', self.COPIA, '--log', 'no-existe.log', stdout=StringIO())

    def test_entiende_lo_que_escribe_delete_me(self):
        """Contrato: las líneas reales del logger `seguridad` en JSON (formato de Railway) sirven de entrada."""
        import logging, os, tempfile
        from core.logging_estructurado import JsonFormatter

        ruta = os.path.join(tempfile.mkdtemp(), 'seguridad.log')
        manejador = logging.FileHandler(ruta, encoding='utf-8')
        manejador.setFormatter(JsonFormatter())
        registro = logging.getLogger('seguridad')
        nivel_anterior = registro.level
        registro.addHandler(manejador)
        registro.setLevel(logging.INFO)
        uid = self.resucitada.pk  # Django pone pk=None al borrar el objeto
        try:
            self.client.force_authenticate(self.resucitada)
            self.assertEqual(self.client.delete('/api/v1/me/').status_code, status.HTTP_204_NO_CONTENT)
        finally:
            registro.removeHandler(manejador)
            registro.setLevel(nivel_anterior)
            manejador.close()

        # "Restaurar la copia": la cuenta vuelve con su fecha de alta anterior a la copia
        Usuario.objects.create(pk=uid, correo='resucitada@example.com')
        Usuario.objects.filter(pk=uid).update(fecha_creacion=self.antes)

        from django.utils import timezone
        self.COPIA = (timezone.now() - timezone.timedelta(minutes=1)).isoformat()
        salida = self._ejecutar('--log', ruta, '--aplicar')
        self.assertIn(f'{uid}: borrada', salida)
        self.assertFalse(Usuario.objects.filter(pk=uid).exists())


MEMORIA = {
    'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


def _imagen(formato='JPEG', tamano=(1200, 800), modo='RGB', exif_gps=False):
    import io
    from PIL import Image
    imagen = Image.new(modo, tamano, (200, 30, 30) if modo == 'RGB' else (200, 30, 30, 0))
    salida = io.BytesIO()
    opciones = {}
    if exif_gps:
        exif = Image.Exif()
        exif[0x0110] = 'Telefono de prueba'          # modelo de cámara
        exif[0x8825] = {1: 'N', 2: (2.0, 26.0, 0.0)}  # GPSInfo
        opciones['exif'] = exif
    imagen.save(salida, format=formato, **opciones)
    return salida.getvalue()


@override_settings(STORAGES=MEMORIA)
class AvatarTests(APITestCase):
    """POST/DELETE /me/avatar/: la foto se limpia, se guarda en el almacenamiento y la anterior se borra."""
    URL = '/api/v1/me/avatar/'

    def setUp(self):
        cache.clear()
        self.usuario = Usuario.objects.create(correo='foto@example.com', nombre='F')
        self.client.force_authenticate(self.usuario)

    def _subir(self, contenido, nombre='foto.jpg', tipo='image/jpeg'):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post(self.URL, {'imagen': SimpleUploadedFile(nombre, contenido, content_type=tipo)},
                                format='multipart')

    def _guardado(self):
        from django.core.files.storage import default_storage
        from apps.usuarios.avatar import nombre_guardado
        self.usuario.refresh_from_db()
        nombre = nombre_guardado(self.usuario.avatar_url)
        return nombre, default_storage

    def test_sube_recorta_y_quita_los_metadatos(self):
        import io
        from PIL import Image
        resp = self._subir(_imagen(exif_gps=True))
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.content)
        self.assertTrue(resp.data['avatar_url'].startswith('http://testserver/media/avatares/'))
        nombre, almacenamiento = self._guardado()
        self.assertIsNotNone(nombre)
        with almacenamiento.open(nombre) as f:
            guardada = Image.open(io.BytesIO(f.read()))
        self.assertEqual(guardada.format, 'JPEG')
        self.assertEqual(guardada.size, (512, 512))
        self.assertEqual(len(guardada.getexif()), 0)  # ni GPS ni modelo de cámara

    def test_png_transparente_y_webp_tambien_valen(self):
        self.assertEqual(self._subir(_imagen('PNG', (300, 300), 'RGBA'), 'f.png', 'image/png').status_code, 200)
        self.assertEqual(self._subir(_imagen('WEBP'), 'f.webp', 'image/webp').status_code, 200)

    def test_subir_otra_borra_la_anterior(self):
        self._subir(_imagen())
        primera, almacenamiento = self._guardado()
        self._subir(_imagen())
        segunda, _ = self._guardado()
        self.assertNotEqual(primera, segunda)
        self.assertFalse(almacenamiento.exists(primera))
        self.assertTrue(almacenamiento.exists(segunda))

    def test_rechaza_lo_que_no_es_imagen_o_es_demasiado_grande(self):
        from apps.usuarios import avatar
        resp = self._subir(b'<?php echo 1; ?>', 'foto.jpg')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('imagen', resp.data)
        self.assertEqual(self.client.post(self.URL, {}, format='multipart').status_code, 400)
        anterior = avatar.MAX_BYTES
        avatar.MAX_BYTES = 100
        try:
            self.assertEqual(self._subir(_imagen()).status_code, 400)
        finally:
            avatar.MAX_BYTES = anterior
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.avatar_url, '')

    def test_quitar_la_foto(self):
        self._subir(_imagen())
        nombre, almacenamiento = self._guardado()
        resp = self.client.delete(self.URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['avatar_url'], '')
        self.assertFalse(almacenamiento.exists(nombre))

    def test_borrar_la_cuenta_borra_la_foto(self):
        self._subir(_imagen())
        nombre, almacenamiento = self._guardado()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete('/api/v1/me/').status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(almacenamiento.exists(nombre))

    def test_avatar_url_no_se_puede_escribir_desde_me(self):
        resp = self.client.patch('/api/v1/me/', {'avatar_url': 'https://rastreo.example/pixel.gif'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.avatar_url, '')

    def test_una_url_ajena_nunca_se_borra(self):
        from apps.usuarios.avatar import nombre_guardado
        self.assertIsNone(nombre_guardado('https://otro.example/media/avatares/../imagenes/lugar.jpg'))
        self.assertIsNone(nombre_guardado('https://cdn.example/media/imagenes/lugares-turisticos/a.jpg'))
        self.assertEqual(nombre_guardado('https://cdn.example/media/avatares/' + 'a' * 32 + '.jpg'),
                         'media/avatares/' + 'a' * 32 + '.jpg')

    def test_hace_falta_iniciar_sesion(self):
        self.client.force_authenticate(None)
        self.assertEqual(self._subir(_imagen()).status_code, status.HTTP_401_UNAUTHORIZED)
