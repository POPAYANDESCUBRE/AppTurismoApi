from django.core.cache import cache
from django.conf import settings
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
