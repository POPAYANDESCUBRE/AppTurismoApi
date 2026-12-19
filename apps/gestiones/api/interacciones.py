from apps.gestiones.api.feeds import resumen_interacciones


class InteraccionesEnListadoMixin:
    """
    Añade a cada página del listado `interacciones`: likes, comentarios y "me gusta" propio de los
    elementos de esa página, con el mismo formato que /explorar/ (una consulta agregada, no una por fila).

    `tipo_interaccion` es la clave de tipo que usa la app ("lugar", "evento", "restaurante",
    "alojamiento" o "noticia"). La respuesta depende del usuario: no cachear estos listados en el servidor.
    """
    tipo_interaccion = None

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        page = getattr(getattr(self, 'paginator', None), 'page', None)
        if isinstance(response.data, dict) and page is not None:
            objetos = list(page.object_list)
            modelo = self.get_queryset().model
            response.data['interacciones'] = resumen_interacciones(
                request, [(self.tipo_interaccion, modelo, objetos)]
            )
        return response
