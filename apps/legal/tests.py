import os
from unittest import mock

from django.core.checks import run_checks
from django.test import TestCase

PAGINAS = ['/legal/privacidad/', '/legal/terminos/', '/legal/cookies/', '/legal/eliminar-cuenta/']
DATOS = {
    'LEGAL_RESPONSABLE': 'Empresa de Prueba S.A.S.', 'LEGAL_IDENTIFICACION': 'NIT 900.000.000-0',
    'LEGAL_CORREO': 'datos@prueba.example', 'LEGAL_DIRECCION': 'Calle 1 # 2-3', 'LEGAL_CIUDAD': 'Popayán',
    'LEGAL_TELEFONO': '+57 300 000 0000', 'LEGAL_VIGENCIA': '1 de enero de 2027', 'LEGAL_RETENCION_BACKUPS_DIAS': '7',
}


class PaginasLegalesTests(TestCase):
    def test_son_publicas_sin_login(self):
        """Play Store exige URLs públicas para la política y el borrado de cuenta."""
        for url in PAGINAS:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    @mock.patch.dict(os.environ, {k: '' for k in DATOS})
    def test_sin_configurar_muestran_marcadores_visibles(self):
        for url in PAGINAS:
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), '[POR COMPLETAR')

    @mock.patch.dict(os.environ, DATOS)
    def test_configuradas_no_quedan_marcadores(self):
        for url in PAGINAS:
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertNotContains(resp, 'POR COMPLETAR')
        self.assertContains(self.client.get('/legal/privacidad/'), 'datos@prueba.example')

    @mock.patch.dict(os.environ, {k: '' for k in DATOS})
    def test_check_deploy_avisa_si_faltan_datos(self):
        ids = [m.id for m in run_checks(include_deployment_checks=True)]
        self.assertIn('legal.W001', ids)

    @mock.patch.dict(os.environ, DATOS)
    def test_check_deploy_sin_aviso_con_datos(self):
        ids = [m.id for m in run_checks(include_deployment_checks=True)]
        self.assertNotIn('legal.W001', ids)


class PoliticaCookiesTests(TestCase):
    """Checklist #49: la política de cookies describe exactamente lo que hace el servidor."""

    def _usuario(self, **extra):
        from apps.usuarios.models import Usuario
        u = Usuario.objects.create(correo='cookies@example.com', **extra)
        u.set_password('Segura123!')
        u.save()
        return u

    def test_paginas_legales_y_health_no_ponen_cookies(self):
        for url in PAGINAS + ['/health/']:
            with self.subTest(url=url):
                self.assertEqual(dict(self.client.get(url).cookies), {})

    def test_la_politica_lista_las_cookies_y_duraciones_reales(self):
        from django.conf import settings
        resp = self.client.get('/legal/cookies/')
        self.assertContains(resp, f'<code>{settings.SESSION_COOKIE_NAME}</code>')
        self.assertContains(resp, f'<code>{settings.CSRF_COOKIE_NAME}</code>')
        self.assertContains(resp, f'{settings.SESSION_COOKIE_AGE // 3600} horas como máximo')
        self.assertContains(resp, 'Hasta que cierras el navegador')
        self.assertContains(self.client.get('/legal/privacidad/'), '/legal/cookies/')

    def test_enlace_de_recuperacion_sesion_corta_y_httponly(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        u = self._usuario()
        url = f'/cuenta/restablecer/{urlsafe_base64_encode(force_bytes(u.pk))}/{default_token_generator.make_token(u)}/'
        cookie = self.client.get(url).cookies['sessionid']
        self.assertEqual(int(cookie['max-age']), 8 * 3600)
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')

    def test_admin_solo_pone_cookies_tecnicas_y_csrf_de_sesion(self):
        self._usuario(is_staff=True, is_superuser=True)
        self.client.get('/admin/login/')
        csrf = self.client.cookies['csrftoken']
        self.assertEqual(csrf['max-age'], '')  # cookie de sesión del navegador
        resp = self.client.post('/admin/login/?next=/admin/', {
            'username': 'cookies@example.com', 'password': 'Segura123!', 'csrfmiddlewaretoken': csrf.value})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(set(self.client.cookies), {'csrftoken', 'sessionid'})


class IdiomaPaginasTests(TestCase):
    """BE-P6: páginas legales en español (referencia), inglés y francés."""

    def test_sin_preferencia_en_espanol_y_sin_aviso_de_traduccion(self):
        resp = self.client.get('/legal/privacidad/')
        self.assertContains(resp, '<html lang="es">')
        self.assertContains(resp, 'Política de tratamiento de datos personales')
        self.assertNotContains(resp, 'prevalece')
        self.assertEqual(resp['Content-Language'], 'es')
        self.assertIn('Accept-Language', resp['Vary'])

    def test_idioma_del_navegador(self):
        resp = self.client.get('/legal/privacidad/', HTTP_ACCEPT_LANGUAGE='en-US,en;q=0.9,es;q=0.5')
        self.assertContains(resp, '<html lang="en">')
        self.assertContains(resp, 'Personal data processing policy')
        self.assertContains(resp, 'Spanish version prevails')
        # Los enlaces entre páginas conservan el idioma
        self.assertContains(resp, 'href="/legal/terminos/?lang=en"')

    def test_lang_en_la_url_manda_sobre_el_navegador(self):
        resp = self.client.get('/legal/terminos/?lang=fr', HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(resp, 'Conditions générales d’utilisation')
        self.assertEqual(resp['Content-Language'], 'fr')

    def test_idioma_sin_traduccion_cae_en_espanol(self):
        resp = self.client.get('/legal/cookies/?lang=de', HTTP_ACCEPT_LANGUAGE='de-DE, it')
        self.assertContains(resp, 'Política de cookies')

    def test_todas_las_paginas_en_los_tres_idiomas_con_los_datos_y_sin_cookies(self):
        titulos = {'es': 'Privacidad', 'en': 'Privacy', 'fr': 'Confidentialité'}
        with mock.patch.dict(os.environ, DATOS):
            for idioma, menu in titulos.items():
                for url in PAGINAS:
                    with self.subTest(idioma=idioma, url=url):
                        resp = self.client.get(f'{url}?lang={idioma}')
                        self.assertEqual(resp.status_code, 200)
                        self.assertContains(resp, f'<html lang="{idioma}">')
                        self.assertContains(resp, f'>{menu}</a>')
                        self.assertContains(resp, 'datos@prueba.example')
                        self.assertNotContains(resp, '[POR COMPLETAR')
                        self.assertEqual(dict(resp.cookies), {})
