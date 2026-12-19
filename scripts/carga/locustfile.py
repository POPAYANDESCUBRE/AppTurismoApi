"""Prueba de carga (#24) del backend: lo que hace la app con un usuario con sesión.

Cada usuario simulado inicia sesión una vez y luego, con pausas de 1-3 s, abre Explorar
(/explorar/ + primera página de cada listado del chip "Todos"), baja por el catálogo,
abre detalles, busca, da "me gusta" y comenta.
"""
import random
from datetime import datetime, timezone
from itertools import count

from locust import HttpUser, between, task

CLAVE = "CargaLocal-2026!"
_ids = count()
LISTADOS = ["lugares", "restaurantes", "alojamientos", "noticias"]
PLURAL = {"lugar": "lugares", "restaurante": "restaurantes", "alojamiento": "alojamientos", "evento": "eventos"}


class Turista(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        correo = f"carga-{next(_ids) % 30}@loadtest.local"
        r = self.client.post("/api/v1/auth/login/", json={"correo": correo, "password": CLAVE}, name="POST auth/login")
        self.client.headers["Authorization"] = f"Bearer {r.json()['access']}"
        pines = self.client.get("/api/v1/mapa/pines/", name="GET mapa/pines").json()
        self.entidades = [(p["tipo"], p["id"]) for p in pines] or [("lugar", 1)]

    def ahora(self):
        return datetime.now(timezone.utc).isoformat()

    @task(4)
    def abrir_explorar(self):
        self.client.get("/api/v1/explorar/", name="GET explorar")
        for l in LISTADOS:
            self.client.get(f"/api/v1/{l}/?page=1", name=f"GET {l} p1")
        self.client.get("/api/v1/eventos/", params={"page": 1, "fecha_fin__gte": self.ahora(), "ordering": "fecha_inicio"},
                        name="GET eventos vigentes p1")

    @task(2)
    def bajar_catalogo(self):
        # Página 2 (casi siempre 404 con pocos datos: Django REST devuelve 404 a una página inexistente)
        with self.client.get("/api/v1/lugares/?page=2", name="GET lugares p2", catch_response=True) as r:
            if r.status_code in (200, 404):
                r.success()

    @task(3)
    def abrir_detalle(self):
        tipo, i = random.choice(self.entidades)
        base = f"/api/v1/{PLURAL[tipo]}/{i}/"
        self.client.get(base, name=f"GET {tipo} detalle")
        self.client.get(base + "valoraciones/", name=f"GET {tipo} valoraciones")

    @task(1)
    def buscar(self):
        self.client.get("/api/v1/buscar/", params={"q": random.choice(["pa", "igle", "hotel", "mus", "res"])}, name="GET buscar")

    @task(1)
    def me_gusta(self):
        tipo, i = random.choice(self.entidades)
        # Un segundo "me gusta" del mismo usuario da 400 a propósito: no es un fallo del servidor
        with self.client.post(f"/api/v1/{PLURAL[tipo]}/{i}/valoraciones/", json={"valoracion": 5, "texto": ""},
                              name="POST me gusta", catch_response=True) as r:
            if r.status_code == 400 and "Ya has dado" in r.text:
                r.success()

    @task(1)
    def comentar(self):
        tipo, i = random.choice(self.entidades)
        self.client.post(f"/api/v1/{PLURAL[tipo]}/{i}/valoraciones/", json={"valoracion": 4, "texto": "Prueba de carga"},
                         name="POST comentario")
