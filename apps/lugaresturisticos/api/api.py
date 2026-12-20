from rest_framework import viewsets, status, permissions
from apps.gestiones.api.interacciones import InteraccionesEnListadoMixin
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from apps.lugaresturisticos.models import LugarTuristico, ImagenLugar, EtiquetaLugar, TipoLugarTuristico
from apps.gestiones.models import ValoracionComentario
from .serializers import LugarTuristicoSerializer, ImagenLugarSerializer, EtiquetaLugarSerializer, TipoLugarTuristicoSerializer
from apps.gestiones.api.serializers import ValoracionComentarioSerializer
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from django.contrib.contenttypes.models import ContentType
from math import radians, sin, cos, sqrt, atan2

class TipoLugarTuristicoViewset(viewsets.ReadOnlyModelViewSet):
    # Catálogo corto: la app lo consume como lista plana (List<Tipo...>), sin envoltorio paginado
    pagination_class = None
    queryset = TipoLugarTuristico.objects.all()
    serializer_class = TipoLugarTuristicoSerializer


class LugarTuristicoViewset(InteraccionesEnListadoMixin, viewsets.ModelViewSet):
    tipo_interaccion = "lugar"
    # Orden estable: sin él, PostgreSQL puede repetir/saltar elementos entre páginas
    queryset = LugarTuristico.objects.filter(estado=True).order_by('-es_destacado', '-rating_avg', 'id').prefetch_related('imagenes', 'etiquetas')
    serializer_class = LugarTuristicoSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['tipo_lugar_turistico', 'es_destacado']
    search_fields = ['nombre', 'descripcion']
    ordering_fields = ['rating_avg', 'rating_count', 'nombre']

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['request'] = self.request
        return context

    def get_permissions(self):
        # imagenes/etiquetas aceptan GET y POST: el permiso depende del método, no solo de la
        # acción (antes cualquier turista con sesión podía añadir imágenes y etiquetas a un lugar).
        if self.action in ['imagenes', 'etiquetas'] and self.request.method not in permissions.SAFE_METHODS:
            permission_classes = [permissions.IsAdminUser]
        # lugares_cercanos faltaba en esta lista: un turista recibía 403 y la sección nunca se veía
        elif self.action in ['list', 'retrieve', 'imagenes', 'etiquetas', 'valoraciones', 'lugares_cercanos']:
            permission_classes = [permissions.IsAuthenticated]
        elif self.action == 'agregar_valoracion':
            permission_classes = [permissions.IsAuthenticated]
        else:
            permission_classes = [permissions.IsAdminUser]
        return [permission() for permission in permission_classes]

    def perform_destroy(self, instance):
        instance.estado = False
        instance.eliminado_en = timezone.now()
        instance.save()

    @action(detail=True, methods=['get', 'post'])
    def imagenes(self, request, pk=None):
        lugar = self.get_object()
        if request.method == 'GET':
            imagenes = lugar.imagenes.all()
            # Con la petición, las URLs de los archivos salen absolutas (como las de la portada)
            serializer = ImagenLugarSerializer(imagenes, many=True, context={'request': request})
            return Response(serializer.data)
        elif request.method == 'POST':
            data = request.data.copy()
            data['lugar'] = lugar.id
            serializer = ImagenLugarSerializer(data=data, context={'request': request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'imagenes/(?P<img_id>\d+)')
    def eliminar_imagen(self, request, pk=None, img_id=None):
        lugar = self.get_object()
        try:
            imagen = lugar.imagenes.get(id=img_id)
            imagen.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        except ImagenLugar.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['get', 'post'])
    def etiquetas(self, request, pk=None):
        lugar = self.get_object()
        if request.method == 'GET':
            etiquetas = lugar.etiquetas.all()
            serializer = EtiquetaLugarSerializer(etiquetas, many=True)
            return Response(serializer.data)
        elif request.method == 'POST':
            data = request.data.copy()
            data['lugar'] = lugar.id
            serializer = EtiquetaLugarSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'etiquetas/(?P<tag_id>\d+)')
    def eliminar_etiqueta(self, request, pk=None, tag_id=None):
        lugar = self.get_object()
        try:
            etiqueta = lugar.etiquetas.get(id=tag_id)
            etiqueta.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        except EtiquetaLugar.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['get', 'post'])
    def valoraciones(self, request, pk=None):
        lugar = self.get_object()
        ct = ContentType.objects.get_for_model(LugarTuristico)
        
        if request.method == 'GET':
            valoraciones = ValoracionComentario.objects.filter(content_type=ct, object_id=lugar.id, estado=True).select_related('usuario').order_by('-id')
            page = self.paginate_queryset(valoraciones)
            if page is not None:
                serializer = ValoracionComentarioSerializer(page, many=True)
                return self.get_paginated_response(serializer.data)
            serializer = ValoracionComentarioSerializer(valoraciones, many=True)
            return Response(serializer.data)
            
        elif request.method == 'POST':
            data = request.data.copy()
            data['tipo_entidad'] = 'lugarturistico'
            data['id_entidad'] = lugar.id

            # Si es un "like" (valoracion=5 y sin texto), verificar que no exista otro like del usuario
            if str(data.get('valoracion')) == '5' and not data.get('texto'):
                if ValoracionComentario.objects.filter(
                    content_type=ct,
                    object_id=lugar.id,
                    usuario=request.user,
                    valoracion=5,
                    texto='',  # TextField(default='') nunca es NULL: un like se guarda con texto vacío
                    estado=True
                ).exists():
                    return Response({"detail": "Ya has dado 'Me gusta' a este lugar."}, status=status.HTTP_400_BAD_REQUEST)

            # Si es un comentario (con texto), permitir múltiples comentarios
            # No hay restricción

            serializer = ValoracionComentarioSerializer(data=data, context={'request': request})
            serializer.is_valid(raise_exception=True)
            serializer.save(usuario=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'], url_path='lugares-cercanos')
    def lugares_cercanos(self, request, pk=None):
        lugar_actual = self.get_object()
        otros_lugares = LugarTuristico.objects.filter(estado=True).exclude(id=lugar_actual.id)

        lugares_con_distancia = []

        for lugar in otros_lugares:
            distancia = self._calcular_distancia_haversine(
                lugar_actual.latitud, 
                lugar_actual.longitud, 
                lugar.latitud, 
                lugar.longitud
            )
            
            if distancia <= 10:  # Filtrar lugares dentro de un radio de 10 km
                lugares_con_distancia.append({
                    'id': lugar.id,
                    'nombre': lugar.nombre,
                    
                    'distancia_km': round(distancia, 1),
                    # URL absoluta, como en los serializers: con la ruta relativa ("/media/...")
                    # la app no podía cargar la imagen
                    'imagen': request.build_absolute_uri(lugar.imagen.url) if lugar.imagen else None,
                    'imagen_miniatura': (request.build_absolute_uri(lugar.imagen_miniatura.url)
                                         if lugar.imagen_miniatura else None),
                    
                    'latitud': lugar.latitud,
                    'longitud': lugar.longitud,
                    
                    'rating_avg': lugar.rating_avg,
                    'rating_count': lugar.rating_count,
                })

        # Ordenar los lugares por distancia
        lugares_con_distancia.sort(key=lambda x: x['distancia_km'])

        return Response(lugares_con_distancia[:3]) 

    def _calcular_distancia_haversine(self, lat1, lon1, lat2, lon2):
        R = 6371  # Radio de la Tierra en km
        
        # Convertir a radianes
        lat1_rad = radians(lat1)
        lat2_rad = radians(lat2)
        lon1_rad = radians(lon1)
        lon2_rad = radians(lon2)

        # Diferencias
        dlat = lat2_rad - lat1_rad
        dlon = lon2_rad - lon1_rad

        # Fórmula de Haversine
        a = sin(dlat / 2)**2 + cos(lat1_rad) * cos(lat2_rad) * sin(dlon / 2)**2
        c = 2 * atan2(sqrt(a), sqrt(1 - a))

        # Distancia
        distancia = R * c
        return distancia