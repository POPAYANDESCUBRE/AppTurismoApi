from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from django.utils import timezone
from datetime import timedelta
from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, Q

# Models
from apps.usuarios.models import Idioma, Nacionalidad, TipoDeCuenta, TipoDocumento
from apps.lugaresturisticos.models import TipoLugarTuristico, LugarTuristico
from apps.eventos.models import TipoEvento, Evento
from apps.alojamientos.models import TipoAlojamiento, TipoHabitacion, Alojamiento
from apps.restaurantes.models import CategoriaMenu, Restaurante
from apps.gestiones.models import RedSocial, ValoracionComentario
from apps.noticias.models import Noticia

# Serializers
from apps.usuarios.api.serializers import IdiomaSerializer, NacionalidadSerializer, TipoDeCuentaSerializer, TipoDocumentoSerializer
from apps.lugaresturisticos.api.serializers import TipoLugarTuristicoSerializer
from apps.eventos.api.serializers import TipoEventoSerializer
from apps.alojamientos.api.serializers import TipoAlojamientoSerializer, TipoHabitacionSerializer
from apps.restaurantes.api.serializers import CategoriaMenuSerializer
from apps.gestiones.api.serializers import RedSocialSerializer


class ConfiguracionView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT, description='Catálogos para los formularios y filtros de la app.')
    @method_decorator(cache_page(60 * 60))
    def get(self, request):
        return Response({
            "idiomas": IdiomaSerializer(Idioma.objects.filter(estado=True), many=True).data,
            "nacionalidades": NacionalidadSerializer(Nacionalidad.objects.filter(estado=True), many=True).data,
            "tipos_documento": TipoDocumentoSerializer(TipoDocumento.objects.filter(estado=True), many=True).data,
            "tipos_cuenta": TipoDeCuentaSerializer(TipoDeCuenta.objects.filter(estado=True), many=True).data,
            "tipos_lugar": TipoLugarTuristicoSerializer(TipoLugarTuristico.objects.filter(estado=True), many=True).data,
            "tipos_evento": TipoEventoSerializer(TipoEvento.objects.filter(estado=True), many=True).data,
            "tipos_alojamiento": TipoAlojamientoSerializer(TipoAlojamiento.objects.filter(estado=True), many=True).data,
            "tipos_habitacion": TipoHabitacionSerializer(TipoHabitacion.objects.filter(estado=True), many=True).data,
            "categorias_menu": CategoriaMenuSerializer(CategoriaMenu.objects.filter(estado=True), many=True).data,
            "redes_sociales": RedSocialSerializer(RedSocial.objects.filter(estado=True), many=True).data,
        })


def get_compact_dict(obj):
    # Helps return compact serialized dictionaries
    base = {
        "id": obj.id,
        "nombre": getattr(obj, 'nombre', getattr(obj, 'titulo', '')),
        "imagen": obj.imagen.url if obj.imagen else None,
        "es_destacado": getattr(obj, 'es_destacado', getattr(obj, 'es_destacada', False)),
    }
    if hasattr(obj, 'rating_avg'):
        base['rating_avg'] = obj.rating_avg
    if hasattr(obj, 'latitud'):
        base['latitud'] = obj.latitud
        base['longitud'] = obj.longitud
    return base


def resumen_interacciones(request, grupos):
    """
    Likes, comentarios y "me gusta" propio de cada entidad, con una consulta agregada por tipo.

    `grupos` = [(tipo, Modelo, objetos)]. Mismo criterio que la app y los endpoints de valoraciones:
    like = valoración 5 sin texto; comentario = valoración con texto; solo valoraciones activas.
    Evita que la app haga una petición por entidad (≈30) y que los contadores se corten en 20.
    """
    es_like = Q(valoracion=5, texto='')
    usuario = request.user if request.user.is_authenticated else None
    resultado = []
    for tipo, modelo, objetos in grupos:
        ids = [o.id for o in objetos]
        if not ids:
            continue
        qs = ValoracionComentario.objects.filter(
            content_type=ContentType.objects.get_for_model(modelo), object_id__in=ids, estado=True
        )
        conteos = {
            fila['object_id']: fila
            for fila in qs.values('object_id').annotate(
                likes=Count('id', filter=es_like),
                comentarios=Count('id', filter=~Q(texto='')),
            )
        }
        propios = set(qs.filter(es_like, usuario=usuario).values_list('object_id', flat=True)) if usuario else set()
        for i in ids:
            fila = conteos.get(i, {})
            resultado.append({
                "tipo": tipo,
                "id": i,
                "likes": fila.get('likes', 0),
                "comentarios": fila.get('comentarios', 0),
                "me_gusta": i in propios,
            })
    return resultado


class ExplorarView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT,
                   description='Pantalla Explorar: destacados, eventos, noticias e `interacciones` (likes, comentarios y '
                               '`me_gusta` del usuario por entidad; por eso no se cachea en el servidor).')
    def get(self, request):
        now = timezone.now()
        next_week = now + timedelta(days=7)

        # Serializers importados
        from apps.lugaresturisticos.api.serializers import LugarTuristicoSerializer
        from apps.eventos.api.serializers import EventoSerializer
        from apps.noticias.api.serializers import NoticiaSerializer
        from apps.restaurantes.api.serializers import RestauranteSerializer
        from apps.alojamientos.api.serializers import AlojamientoSerializer

        # Lugares destacados (top 5 con mejor rating)
        lugares_destacados = list(LugarTuristico.objects.filter(estado=True, es_destacado=True).order_by('-rating_avg')[:5])

        # Eventos próximos (próxima semana + eventos destacados)
        eventos_semana = list(Evento.objects.filter(
            estado=True,
            fecha_inicio__gte=now
        ).order_by('fecha_inicio')[:5])

        # Noticias recientes (últimas 3)
        noticias_recientes = list(Noticia.objects.filter(estado=True).order_by('-publicado_en', '-fecha_creacion')[:3])
        
        # Restaurantes destacados (top 5 con mejor rating)
        restaurante_list = list(Restaurante.objects.filter(estado=True, es_destacado=True).order_by('-rating_avg')[:5])
        
        # Alojamientos destacados (top 5 con mejor rating)
        alojamiento_list = list(Alojamiento.objects.filter(estado=True, es_destacado=True).order_by('-rating_avg')[:5])

        # ESTRUCTURA SIMPLE QUE EL FRONTEND ESPERA
        # Pasar contexto con el request para que los serializers puedan acceder al usuario autenticado
        context = {'request': request}
        return Response({
            "destacados": LugarTuristicoSerializer(lugares_destacados, many=True, context=context).data,
            "eventos": EventoSerializer(eventos_semana, many=True, context=context).data,
            "noticias": NoticiaSerializer(noticias_recientes, many=True, context=context).data,
            "restaurantes": RestauranteSerializer(restaurante_list, many=True, context=context).data,
            "alojamientos": AlojamientoSerializer(alojamiento_list, many=True, context=context).data,
            # Contadores de la tarjeta de cada entidad: las claves de "tipo" son las que usa la app
            "interacciones": resumen_interacciones(request, [
                ("lugar", LugarTuristico, lugares_destacados),
                ("evento", Evento, eventos_semana),
                ("restaurante", Restaurante, restaurante_list),
                ("alojamiento", Alojamiento, alojamiento_list),
                ("noticia", Noticia, noticias_recientes),
            ]),
        })


class MapaPinesView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT,
                   description='Pines del mapa (lugares, restaurantes, alojamientos y eventos). Los ids se repiten entre '
                               'tipos: identificar cada pin por `tipo` + `id`.')
    def get(self, request):
        pines = []
        
        for lugar in LugarTuristico.objects.filter(estado=True):
            if lugar.latitud and lugar.longitud:
                pines.append({"id": lugar.id, "tipo": "lugar", "nombre": lugar.nombre, "latitud": lugar.latitud, "longitud": lugar.longitud, "rating_avg": lugar.rating_avg})
                
        for rest in Restaurante.objects.filter(estado=True):
            if rest.latitud and rest.longitud:
                pines.append({"id": rest.id, "tipo": "restaurante", "nombre": rest.nombre, "latitud": rest.latitud, "longitud": rest.longitud, "rating_avg": rest.rating_avg})
                
        for aloj in Alojamiento.objects.filter(estado=True):
            if aloj.latitud and aloj.longitud:
                pines.append({"id": aloj.id, "tipo": "alojamiento", "nombre": aloj.nombre, "latitud": aloj.latitud, "longitud": aloj.longitud, "rating_avg": aloj.rating_avg})
                
        for ev in Evento.objects.filter(estado=True):
            if ev.latitud and ev.longitud:
                pines.append({"id": ev.id, "tipo": "evento", "nombre": ev.nombre, "latitud": ev.latitud, "longitud": ev.longitud, "rating_avg": ev.rating_avg})
                
        return Response(pines)


class BuscarView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT,
                   parameters=[OpenApiParameter('q', str, required=True, description='Texto a buscar (mínimo 2 caracteres).')],
                   description='Búsqueda en lugares, eventos y noticias.')
    def get(self, request):
        query = request.query_params.get('q', '')
        if len(query) < 2:
            return Response({"detail": "La consulta de búsqueda debe tener al menos 2 caracteres."}, status=400)

        # Serializers importados
        from apps.lugaresturisticos.api.serializers import LugarTuristicoSerializer
        from apps.eventos.api.serializers import EventoSerializer
        from apps.noticias.api.serializers import NoticiaSerializer
        from apps.restaurantes.api.serializers import RestauranteSerializer
        from apps.alojamientos.api.serializers import AlojamientoSerializer

        lugares = LugarTuristico.objects.filter(estado=True).filter(Q(nombre__icontains=query) | Q(descripcion__icontains=query))[:5]
        restaurantes = Restaurante.objects.filter(estado=True).filter(Q(nombre__icontains=query) | Q(descripcion__icontains=query))[:5]
        alojamientos = Alojamiento.objects.filter(estado=True).filter(Q(nombre__icontains=query) | Q(descripcion__icontains=query))[:5]
        eventos = Evento.objects.filter(estado=True).filter(Q(nombre__icontains=query) | Q(descripcion__icontains=query))[:5]
        noticias = Noticia.objects.filter(estado=True).filter(Q(titulo__icontains=query) | Q(extracto__icontains=query))[:5]

        context = {'request': request}
        return Response({
            "lugares": LugarTuristicoSerializer(lugares, many=True, context=context).data,
            "restaurantes": RestauranteSerializer(restaurantes, many=True, context=context).data,
            "alojamientos": AlojamientoSerializer(alojamientos, many=True, context=context).data,
            "eventos": EventoSerializer(eventos, many=True, context=context).data,
            "noticias": NoticiaSerializer(noticias, many=True, context=context).data,
        })
