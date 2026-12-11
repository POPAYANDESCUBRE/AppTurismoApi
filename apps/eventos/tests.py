from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.eventos.models import Evento
from apps.usuarios.models import Usuario


class EventosVigentesTests(APITestCase):
    """La pestaña de eventos de la app pide ?fecha_fin__gte=<ahora>&ordering=fecha_inicio."""

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(Usuario.objects.create(correo="ev@example.com"))
        ahora = timezone.now()

        def crear(nombre, inicio, fin):
            return Evento.objects.create(nombre=nombre, descripcion="d", direccion="x", latitud=2.44,
                                         longitud=-76.60, fecha_inicio=ahora + inicio, fecha_fin=ahora + fin)

        self.pasado = crear("Pasado", timedelta(days=-10), timedelta(days=-9))
        self.en_curso = crear("En curso", timedelta(days=-1), timedelta(days=1))
        self.futuro_lejano = crear("Futuro lejano", timedelta(days=30), timedelta(days=31))
        self.futuro = crear("Futuro", timedelta(days=2), timedelta(days=3))
        self.ahora = ahora

    def _nombres(self, resp):
        return [e["nombre"] for e in resp.data["results"]]

    def test_vigentes_excluye_pasados_e_incluye_en_curso(self):
        resp = self.client.get("/api/v1/eventos/", {"fecha_fin__gte": self.ahora.isoformat(),
                                                    "ordering": "fecha_inicio"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(self._nombres(resp), ["En curso", "Futuro", "Futuro lejano"])

    def test_orden_por_defecto_es_fecha_inicio(self):
        resp = self.client.get("/api/v1/eventos/")
        self.assertEqual(self._nombres(resp), ["Pasado", "En curso", "Futuro", "Futuro lejano"])
