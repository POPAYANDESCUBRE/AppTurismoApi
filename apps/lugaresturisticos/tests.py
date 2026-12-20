from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

from apps.gestiones.models import ValoracionComentario
from apps.lugaresturisticos.models import LugarTuristico
from apps.usuarios.models import Usuario


class LugarValoracionesLikeTests(APITestCase):
    """Regresión: un usuario no puede dar 'Me gusta' dos veces al mismo lugar."""

    def setUp(self):
        cache.clear()
        self.usuario = Usuario.objects.create(correo="ana@example.com", nombre="Ana", apellido="P")
        self.otro = Usuario.objects.create(correo="luis@example.com", nombre="Luis", apellido="Q")
        self.lugar = LugarTuristico.objects.create(
            nombre="Puente del Humilladero", descripcion="d", direccion="x", latitud=2.44, longitud=-76.60
        )
        self.url = f"/api/v1/lugares/{self.lugar.id}/valoraciones/"

    def _likes(self, usuario):
        return ValoracionComentario.objects.filter(usuario=usuario, valoracion=5, texto="", estado=True).count()

    def test_like_duplicado_es_rechazado(self):
        self.client.force_authenticate(self.usuario)
        primero = self.client.post(self.url, {"valoracion": 5}, format="json")
        segundo = self.client.post(self.url, {"valoracion": 5}, format="json")

        self.assertEqual(primero.status_code, status.HTTP_201_CREATED)
        self.assertEqual(segundo.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._likes(self.usuario), 1)

    def test_like_duplicado_con_valoracion_como_string(self):
        self.client.force_authenticate(self.usuario)
        self.client.post(self.url, {"valoracion": "5"})  # multipart/form: llega como string
        segundo = self.client.post(self.url, {"valoracion": "5"})

        self.assertEqual(segundo.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._likes(self.usuario), 1)

    def test_like_de_otro_usuario_no_bloquea(self):
        self.client.force_authenticate(self.otro)
        self.client.post(self.url, {"valoracion": 5}, format="json")

        self.client.force_authenticate(self.usuario)
        resp = self.client.post(self.url, {"valoracion": 5}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_comentarios_multiples_permitidos(self):
        self.client.force_authenticate(self.usuario)
        for texto in ("Muy bonito", "Volvería"):
            resp = self.client.post(self.url, {"valoracion": 5, "texto": texto}, format="json")
            self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_listado_muestra_nombre_publico_sin_datos_personales(self):
        """Reseñas con "Nombre I.": ni el correo ni el apellido completo salen en la respuesta."""
        self.usuario.nombre, self.usuario.apellido = "ana maría", "muñoz"
        self.usuario.save()
        sin_nombre = Usuario.objects.create(correo="x@example.com")
        for autor, texto in ((self.usuario, "Muy bonito"), (sin_nombre, "Volvería")):
            self.client.force_authenticate(autor)
            self.client.post(self.url, {"valoracion": 4, "texto": texto}, format="json")
        self.client.force_authenticate(self.otro)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as con_dos:
            resp = self.client.get(self.url)
        tercero = Usuario.objects.create(correo="z@example.com", nombre="Eva", apellido="R")
        ValoracionComentario.objects.create(usuario=tercero, content_object=self.lugar, valoracion=3, texto="Bien")
        with CaptureQueriesContext(connection) as con_tres:
            self.client.get(self.url)
        # select_related: una reseña más no añade una consulta para leer su autor
        self.assertEqual(len(con_dos), len(con_tres))
        resultados = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        autores = {r["texto"]: r["autor"] for r in resultados}
        self.assertEqual(autores, {"Muy bonito": "Ana M.", "Volvería": None})
        self.assertNotIn("muñoz", str(resp.content.decode()).lower())
        self.assertNotIn("@example.com", resp.content.decode())

    def test_listado_incluye_autor_para_que_la_app_identifique_su_like(self):
        self.client.force_authenticate(self.usuario)
        self.client.post(self.url, {"valoracion": 5}, format="json")
        resp = self.client.get(self.url)
        resultados = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        self.assertEqual(resultados[0]["usuario"], self.usuario.id)

    def test_no_se_puede_borrar_valoracion_ajena(self):
        self.client.force_authenticate(self.otro)
        self.client.post(self.url, {"valoracion": 5}, format="json")
        ajena = ValoracionComentario.objects.get(usuario=self.otro)

        self.client.force_authenticate(self.usuario)
        resp = self.client.delete(f"/api/v1/valoraciones/{ajena.id}/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
        ajena.refresh_from_db()
        self.assertTrue(ajena.estado)


class TiposLugarTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.client.force_authenticate(Usuario.objects.create(correo="t@example.com"))

    def test_listado_de_tipos_responde(self):
        """Regresión: el viewset no tenía serializer_class y el endpoint fallaba con 500."""
        resp = self.client.get("/api/v1/lugares/tipos/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_catalogos_de_tipos_son_listas_planas(self):
        """La app deserializa List<Tipo...>: un envoltorio paginado {count, results} rompería el parseo."""
        for url in ["/api/v1/lugares/tipos/", "/api/v1/eventos/tipos/", "/api/v1/restaurantes/tipos/",
                    "/api/v1/alojamientos/tipos/", "/api/v1/alojamientos/tipos-habitacion/"]:
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, status.HTTP_200_OK)
                self.assertIsInstance(resp.json(), list)


class CompresionTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.client.force_authenticate(Usuario.objects.create(correo="gz@example.com"))
        for i in range(10):
            LugarTuristico.objects.create(nombre=f"Lugar {i}", descripcion="Descripción larga " * 10,
                                          direccion="Centro", latitud=2.44, longitud=-76.60)

    def test_respuesta_json_se_comprime_con_gzip(self):
        resp = self.client.get("/api/v1/lugares/", HTTP_ACCEPT_ENCODING="gzip")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp["Content-Encoding"], "gzip")

    def test_sin_accept_encoding_no_se_comprime(self):
        resp = self.client.get("/api/v1/lugares/")
        self.assertFalse(resp.has_header("Content-Encoding"))
