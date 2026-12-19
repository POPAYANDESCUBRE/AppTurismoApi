from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from apps.gestiones.models import Favorito, ValoracionComentario
from apps.lugaresturisticos.models import LugarTuristico
from apps.restaurantes.models import Restaurante
from apps.usuarios.models import Usuario

URL = "/api/v1/favoritos/"


class FavoritosTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = Usuario.objects.create(correo="f@example.com")
        self.client.force_authenticate(self.user)
        geo = dict(descripcion="d", direccion="x", latitud=2.44, longitud=-76.60)
        self.lugar = LugarTuristico.objects.create(nombre="L", **geo)
        self.restaurante = Restaurante.objects.create(nombre="R", **geo)
        # Mismo id numérico en dos tipos distintos: no deben confundirse
        self.assertEqual(self.lugar.id, self.restaurante.id)

    def test_crear_favorito_de_lugar_con_clave_lugarturistico(self):
        resp = self.client.post(URL, {"tipo_entidad": "lugarturistico", "id_entidad": self.lugar.id}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_clave_lugar_no_es_valida(self):
        """Documenta el contrato: la app debe enviar 'lugarturistico', no 'lugar'."""
        resp = self.client.post(URL, {"tipo_entidad": "lugar", "id_entidad": self.lugar.id}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_filtro_por_tipo_e_id_distingue_entidades(self):
        Favorito.objects.create(usuario=self.user, content_type=ContentType.objects.get_for_model(LugarTuristico),
                                object_id=self.lugar.id)
        fav_rest = Favorito.objects.create(usuario=self.user,
                                           content_type=ContentType.objects.get_for_model(Restaurante),
                                           object_id=self.restaurante.id)
        resp = self.client.get(URL, {"tipo_entidad": "restaurante", "id_entidad": self.restaurante.id})
        ids = [f["id"] for f in resp.json()["results"]]
        self.assertEqual(ids, [fav_rest.id])

    def test_filtro_invalido_devuelve_vacio(self):
        Favorito.objects.create(usuario=self.user, content_type=ContentType.objects.get_for_model(LugarTuristico),
                                object_id=self.lugar.id)
        self.assertEqual(self.client.get(URL, {"tipo_entidad": "nada"}).json()["count"], 0)
        self.assertEqual(self.client.get(URL, {"id_entidad": "abc"}).json()["count"], 0)


class MisValoracionesTests(APITestCase):
    """/valoraciones/ (solo las propias) con filtros por entidad.

    La app lo usa para quitar un like: antes buscaba el like en la primera página de
    valoraciones de la entidad y, si había más de 20, no lo encontraba (FE-P4).
    """

    URL = "/api/v1/valoraciones/"

    def setUp(self):
        cache.clear()
        geo = dict(descripcion="d", direccion="x", latitud=2.44, longitud=-76.60)
        self.lugar = LugarTuristico.objects.create(nombre="L", **geo)
        self.restaurante = Restaurante.objects.create(nombre="R", **geo)
        self.yo = Usuario.objects.create(correo="yo@example.com")
        self.otro = Usuario.objects.create(correo="otro@example.com")
        self.ct_lugar = ContentType.objects.get_for_model(LugarTuristico)
        # 25 likes ajenos antes que el mío: el mío queda fuera de la primera página
        for i in range(25):
            u = Usuario.objects.create(correo=f"u{i}@example.com")
            ValoracionComentario.objects.create(usuario=u, content_type=self.ct_lugar,
                                                object_id=self.lugar.id, valoracion=5, texto="")
        self.mi_like = ValoracionComentario.objects.create(usuario=self.yo, content_type=self.ct_lugar,
                                                           object_id=self.lugar.id, valoracion=5, texto="")
        ValoracionComentario.objects.create(usuario=self.yo,
                                            content_type=ContentType.objects.get_for_model(Restaurante),
                                            object_id=self.restaurante.id, valoracion=5, texto="")
        self.client.force_authenticate(self.yo)

    def test_encuentra_mi_like_aunque_haya_muchos_ajenos(self):
        resp = self.client.get(self.URL, {"tipo_entidad": "lugarturistico", "id_entidad": self.lugar.id})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual([v["id"] for v in resp.json()["results"]], [self.mi_like.id])

    def test_no_devuelve_valoraciones_ajenas(self):
        self.client.force_authenticate(self.otro)
        resp = self.client.get(self.URL, {"tipo_entidad": "lugarturistico", "id_entidad": self.lugar.id})
        self.assertEqual(resp.json()["count"], 0)

    def test_filtro_invalido_devuelve_vacio(self):
        self.assertEqual(self.client.get(self.URL, {"tipo_entidad": "lugar"}).json()["count"], 0)
        self.assertEqual(self.client.get(self.URL, {"id_entidad": "1;DROP"}).json()["count"], 0)

    def test_listado_por_entidad_ordenado_y_sin_duplicados_entre_paginas(self):
        url = f"/api/v1/lugares/{self.lugar.id}/valoraciones/"
        p1 = self.client.get(url).json()
        p2 = self.client.get(p1["next"]).json()
        ids = [v["id"] for v in p1["results"] + p2["results"]]
        self.assertEqual(len(ids), 26)
        self.assertEqual(len(set(ids)), 26)
        self.assertEqual(ids, sorted(ids, reverse=True))


class ExplorarInteraccionesTests(APITestCase):
    """/explorar/ devuelve los contadores de cada tarjeta (antes la app hacía ≈30 peticiones)."""

    def setUp(self):
        cache.clear()
        geo = dict(descripcion="d", direccion="x", latitud=2.44, longitud=-76.60)
        self.lugar = LugarTuristico.objects.create(nombre="L", es_destacado=True, **geo)
        self.otro = LugarTuristico.objects.create(nombre="L2", es_destacado=True, **geo)
        self.restaurante = Restaurante.objects.create(nombre="R", es_destacado=True, **geo)
        self.yo = Usuario.objects.create(correo="yo@example.com")
        ct = ContentType.objects.get_for_model(LugarTuristico)

        def val(usuario, valoracion, texto="", estado=True, obj=self.lugar, ct=ct):
            ValoracionComentario.objects.create(usuario=usuario, content_type=ct, object_id=obj.id,
                                                valoracion=valoracion, texto=texto, estado=estado)
        # 25 likes de otros usuarios: más que una página (20)
        for i in range(25):
            val(Usuario.objects.create(correo=f"u{i}@example.com"), 5)
        val(self.yo, 5)                                  # like propio
        val(self.yo, 4, texto="Muy bonito")               # comentario
        val(self.yo, 5, texto="Excelente")                # comentario con 5: no es like
        val(None, 5, estado=False)                        # like borrado: no cuenta
        # Restaurante con el mismo id que el lugar: no debe mezclarse
        val(self.yo, 5, obj=self.restaurante, ct=ContentType.objects.get_for_model(Restaurante))

    def interacciones(self):
        resp = self.client.get("/api/v1/explorar/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return {(i["tipo"], i["id"]): i for i in resp.json()["interacciones"]}

    def test_contadores_completos_y_por_tipo(self):
        datos = self.interacciones()
        lugar = datos[("lugar", self.lugar.id)]
        self.assertEqual((lugar["likes"], lugar["comentarios"]), (26, 2))
        self.assertEqual((datos[("lugar", self.otro.id)]["likes"], datos[("lugar", self.otro.id)]["comentarios"]), (0, 0))
        self.assertEqual(datos[("restaurante", self.restaurante.id)]["likes"], 1)

    def test_me_gusta_solo_con_sesion(self):
        self.assertFalse(self.interacciones()[("lugar", self.lugar.id)]["me_gusta"])
        self.client.force_authenticate(self.yo)
        datos = self.interacciones()
        self.assertTrue(datos[("lugar", self.lugar.id)]["me_gusta"])
        self.assertFalse(datos[("lugar", self.otro.id)]["me_gusta"])

    def test_numero_de_consultas_no_crece_con_las_valoraciones(self):
        """Una consulta agregada por tipo, no una por entidad."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.client.get("/api/v1/explorar/")
        consultas = [q["sql"] for q in ctx.captured_queries if "ValoracionComentario" in q["sql"]]
        self.assertLessEqual(len(consultas), 2 * 5)


class ListadosConInteraccionesTests(APITestCase):
    """Los listados (/lugares/, /restaurantes/…) traen los contadores de su página, como /explorar/.
    La app los usa en las tarjetas de los chips de Explorar (me gusta, comentarios y corazón propio)."""

    def setUp(self):
        cache.clear()
        geo = dict(descripcion="d", direccion="x", latitud=2.44, longitud=-76.60)
        # 25 lugares: dos páginas (PAGE_SIZE = 20)
        self.lugares = [LugarTuristico.objects.create(nombre=f"L{i}", **geo) for i in range(25)]
        self.restaurante = Restaurante.objects.create(nombre="R", **geo)
        self.yo = Usuario.objects.create(correo="yo@example.com")
        self.otro = Usuario.objects.create(correo="otro@example.com")
        ct = ContentType.objects.get_for_model(LugarTuristico)
        self.primero = self.lugares[0]
        for usuario in (self.yo, self.otro):
            ValoracionComentario.objects.create(usuario=usuario, content_type=ct, object_id=self.primero.id,
                                                valoracion=5, texto="")
        ValoracionComentario.objects.create(usuario=self.otro, content_type=ct, object_id=self.primero.id,
                                            valoracion=4, texto="Bonito")
        self.client.force_authenticate(self.yo)

    def interacciones(self, url):
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        cuerpo = resp.json()
        return cuerpo, {(i["tipo"], i["id"]): i for i in cuerpo["interacciones"]}

    def test_contadores_y_me_gusta_de_cada_elemento_de_la_pagina(self):
        cuerpo, datos = self.interacciones("/api/v1/lugares/")
        ids_pagina = {r["id"] for r in cuerpo["results"]}
        self.assertEqual({i for (_, i) in datos}, ids_pagina)
        primero = datos[("lugar", self.primero.id)]
        self.assertEqual((primero["likes"], primero["comentarios"], primero["me_gusta"]), (2, 1, True))

    def test_la_segunda_pagina_trae_los_suyos(self):
        cuerpo, datos = self.interacciones("/api/v1/lugares/?page=2")
        self.assertEqual(len(cuerpo["results"]), 5)
        self.assertEqual({i for (_, i) in datos}, {r["id"] for r in cuerpo["results"]})

    def test_tipo_correcto_en_cada_listado(self):
        _, datos = self.interacciones("/api/v1/restaurantes/")
        self.assertIn(("restaurante", self.restaurante.id), datos)
        self.assertEqual(datos[("restaurante", self.restaurante.id)]["likes"], 0)

    def test_eventos_alojamientos_y_noticias_tambien(self):
        for url in ("/api/v1/eventos/", "/api/v1/alojamientos/", "/api/v1/noticias/"):
            cuerpo, _ = self.interacciones(url)
            self.assertIn("interacciones", cuerpo)
