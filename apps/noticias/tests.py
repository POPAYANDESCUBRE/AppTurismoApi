from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.noticias.models import Noticia
from apps.usuarios.models import Usuario


class NoticiaContratoTests(APITestCase):
    """Contrato con la app (Noticia en ApiModels.kt): el detalle de noticia lee estos campos."""

    def setUp(self):
        self.client.force_authenticate(Usuario.objects.create(correo='lector@example.com'))
        self.noticia = Noticia.objects.create(
            titulo='Cierre vial', extracto='Resumen', cuerpo='Texto completo', categoria='alertas',
            nivel_alerta='advertencia', es_destacada=True, publicado_en=timezone.now(),
        )

    def test_detalle_incluye_los_campos_que_usa_la_app(self):
        resp = self.client.get(f'/api/v1/noticias/{self.noticia.id}/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for campo in ('id', 'titulo', 'extracto', 'contenido', 'categoria', 'nivel_alerta',
                      'es_destacada', 'imagen', 'fecha_publicacion'):
            self.assertIn(campo, resp.data)
        self.assertEqual(resp.data['contenido'], 'Texto completo')
        self.assertEqual(resp.data['categoria'], 'alertas')

    def test_noticia_retirada_no_se_puede_abrir(self):
        self.noticia.estado = False
        self.noticia.save()
        self.assertEqual(self.client.get(f'/api/v1/noticias/{self.noticia.id}/').status_code,
                         status.HTTP_404_NOT_FOUND)

    def test_requiere_sesion(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'/api/v1/noticias/{self.noticia.id}/').status_code,
                         status.HTTP_401_UNAUTHORIZED)
