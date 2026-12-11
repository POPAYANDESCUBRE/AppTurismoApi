import os
from unittest import mock

from django.core.checks import run_checks
from django.test import TestCase

PAGINAS = ['/legal/privacidad/', '/legal/terminos/', '/legal/eliminar-cuenta/']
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
