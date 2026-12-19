from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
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


class ZonaHorariaEventosTests(APITestCase):
    """TIME_ZONE = 'America/Bogota': la API da la hora de Popayán y el comando corrige los datos antiguos."""

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(Usuario.objects.create(correo="tz@example.com"))
        # Como quedaba con TIME_ZONE='UTC': "08:00" escrito en el admin se guardaba como 08:00 UTC
        self.evento = Evento.objects.create(
            nombre="Fiestas", descripcion="d", direccion="x", latitud=2.44, longitud=-76.60,
            fecha_inicio=datetime(2026, 12, 19, 8, 0, tzinfo=dt_timezone.utc),
            fecha_fin=datetime(2026, 12, 19, 18, 0, tzinfo=dt_timezone.utc))

    def test_la_api_devuelve_la_hora_de_popayan(self):
        resp = self.client.get(f"/api/v1/eventos/{self.evento.id}/")
        self.assertEqual(resp.data["fecha_inicio"], "2026-12-19T03:00:00-05:00")

    def test_el_comando_sin_aplicar_no_cambia_nada(self):
        salida = StringIO()
        call_command("corregir_fechas_eventos", stdout=salida)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.fecha_inicio, datetime(2026, 12, 19, 8, 0, tzinfo=dt_timezone.utc))
        self.assertIn("2026-12-19 03:00 -> 2026-12-19 08:00", salida.getvalue())

    def test_el_comando_reinterpreta_la_hora_como_de_popayan(self):
        otro = Evento.objects.create(
            nombre="Otro", descripcion="d", direccion="x", latitud=2.44, longitud=-76.60,
            fecha_inicio=datetime(2027, 1, 1, 10, 0, tzinfo=dt_timezone.utc),
            fecha_fin=datetime(2027, 1, 1, 12, 0, tzinfo=dt_timezone.utc))
        call_command("corregir_fechas_eventos", "--aplicar", "--ids", str(self.evento.id), stdout=StringIO())
        self.evento.refresh_from_db()
        otro.refresh_from_db()
        # 08:00 de Popayán = 13:00 UTC
        self.assertEqual(self.evento.fecha_inicio, datetime(2026, 12, 19, 13, 0, tzinfo=dt_timezone.utc))
        self.assertEqual(self.evento.fecha_fin, datetime(2026, 12, 19, 23, 0, tzinfo=dt_timezone.utc))
        self.assertEqual(otro.fecha_inicio, datetime(2027, 1, 1, 10, 0, tzinfo=dt_timezone.utc), "--ids limita")
        resp = self.client.get(f"/api/v1/eventos/{self.evento.id}/")
        self.assertEqual(resp.data["fecha_inicio"], "2026-12-19T08:00:00-05:00")
