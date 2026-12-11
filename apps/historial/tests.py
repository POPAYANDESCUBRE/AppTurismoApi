from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from apps.gestiones.models import Favorito
from apps.historial.models import HistorialNavegacion
from apps.lugaresturisticos.models import LugarTuristico
from apps.restaurantes.models import Restaurante
from apps.usuarios.models import Usuario

BOGOTA = ZoneInfo("America/Bogota")
URL = "/api/v1/historial/resumen/"


class ResumenHistorialTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = Usuario.objects.create(correo="h@example.com")
        self.otro = Usuario.objects.create(correo="otro@example.com")
        self.client.force_authenticate(self.user)
        geo = dict(descripcion="d", direccion="x", latitud=2.44, longitud=-76.60)
        self.lugares = [LugarTuristico.objects.create(nombre=f"L{i}", **geo) for i in range(3)]
        self.restaurante = Restaurante.objects.create(nombre="R", **geo)
        self.ct_lugar = ContentType.objects.get_for_model(LugarTuristico)
        self.ct_rest = ContentType.objects.get_for_model(Restaurante)

    def visita(self, obj, ct, cuando, usuario=None):
        h = HistorialNavegacion.objects.create(usuario=usuario or self.user, content_type=ct, object_id=obj.id)
        # visto_en es auto_now_add: se fija después
        HistorialNavegacion.objects.filter(pk=h.pk).update(visto_en=cuando)

    def test_cuenta_todo_el_historial_no_solo_una_pagina(self):
        # 25 visitas (más que una página de 20) en 25 días distintos
        for d in range(25):
            self.visita(self.lugares[d % 3], self.ct_lugar, datetime(2026, 1, 1 + d, 12, tzinfo=BOGOTA))
        resp = self.client.get(URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["dias_totales"], 25)
        self.assertEqual(resp.json()["lugares_visitados"], 3)

    def test_dias_en_hora_de_colombia(self):
        # 23:30 en Bogotá = 04:30 UTC del día siguiente: sigue siendo el mismo día local
        self.visita(self.lugares[0], self.ct_lugar, datetime(2026, 3, 10, 9, tzinfo=BOGOTA))
        self.visita(self.lugares[0], self.ct_lugar, datetime(2026, 3, 10, 23, 30, tzinfo=BOGOTA))
        self.assertEqual(self.client.get(URL).json()["dias_totales"], 1)

    def test_lugares_excluye_otras_entidades_y_otros_usuarios(self):
        cuando = datetime(2026, 5, 1, 12, tzinfo=BOGOTA)
        self.visita(self.lugares[0], self.ct_lugar, cuando)
        self.visita(self.restaurante, self.ct_rest, cuando)
        self.visita(self.lugares[1], self.ct_lugar, cuando, usuario=self.otro)
        data = self.client.get(URL).json()
        self.assertEqual(data["lugares_visitados"], 1)
        self.assertEqual(data["dias_totales"], 1)

    def test_filtro_por_anio(self):
        self.visita(self.lugares[0], self.ct_lugar, datetime(2025, 12, 31, 22, tzinfo=BOGOTA))
        self.visita(self.lugares[1], self.ct_lugar, datetime(2026, 1, 2, 12, tzinfo=BOGOTA))
        self.assertEqual(self.client.get(URL, {"anio": 2026}).json()["lugares_visitados"], 1)
        self.assertEqual(self.client.get(URL, {"anio": 2025}).json()["lugares_visitados"], 1)
        self.assertEqual(self.client.get(URL, {"anio": "x"}).status_code, status.HTTP_400_BAD_REQUEST)

    def test_favoritos_de_lugares(self):
        Favorito.objects.create(usuario=self.user, content_type=self.ct_lugar, object_id=self.lugares[0].id)
        Favorito.objects.create(usuario=self.user, content_type=self.ct_rest, object_id=self.restaurante.id)
        self.assertEqual(self.client.get(URL).json()["favoritos"], 1)

    def test_requiere_autenticacion(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(URL).status_code, status.HTTP_401_UNAUTHORIZED)
