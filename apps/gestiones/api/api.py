from rest_framework import viewsets, status, permissions
from rest_framework.response import Response
from django.utils import timezone
from apps.gestiones.models import Favorito, ValoracionComentario, RedSocial, EnlaceRedSocial
from .serializers import FavoritoSerializer, ValoracionComentarioSerializer, RedSocialSerializer, EnlaceRedSocialSerializer, MODEL_MAPPING
from django.contrib.contenttypes.models import ContentType


class RedSocialViewset(viewsets.ReadOnlyModelViewSet):
    queryset = RedSocial.objects.all()
    serializer_class = RedSocialSerializer


class EnlaceRedSocialViewset(viewsets.ModelViewSet):
    queryset = EnlaceRedSocial.objects.all()
    serializer_class = EnlaceRedSocialSerializer
    
    def get_permissions(self):
        return [permissions.IsAdminUser()]

    def perform_destroy(self, instance):
        instance.estado = False
        instance.eliminado_en = timezone.now()
        instance.save()


def filtrar_por_entidad(qs, params):
    """Filtros opcionales `?tipo_entidad=&id_entidad=` para localizar el favorito o la
    valoración propia de una entidad sin recorrer páginas.

    `tipo_entidad` usa las claves de MODEL_MAPPING (p. ej. `lugarturistico`). Un valor
    inválido devuelve una lista vacía. Orden estable: sin él la paginación repite u omite filas.
    """
    tipo = params.get('tipo_entidad')
    if tipo:
        model_class = MODEL_MAPPING.get(tipo)
        if model_class is None:
            return qs.none()
        qs = qs.filter(content_type=ContentType.objects.get_for_model(model_class))
    id_entidad = params.get('id_entidad')
    if id_entidad:
        if not id_entidad.isdigit():
            return qs.none()
        qs = qs.filter(object_id=int(id_entidad))
    return qs.order_by('-id')


class FavoritoViewset(viewsets.ModelViewSet):
    serializer_class = FavoritoSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):  # esquema de /api/docs/ (usuario anónimo)
            return Favorito.objects.none()
        qs = Favorito.objects.filter(usuario=self.request.user, estado=True)
        return filtrar_por_entidad(qs, self.request.query_params)

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        serializer = self.get_serializer(data=data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        
        # Ensure user can only create for themselves
        serializer.save(usuario=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        instance.delete()  # Hard delete

class ValoracionComentarioViewset(viewsets.ModelViewSet):
    serializer_class = ValoracionComentarioSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):  # esquema de /api/docs/ (usuario anónimo)
            return ValoracionComentario.objects.none()
        # Only return current user's own reviews
        qs = ValoracionComentario.objects.filter(usuario=self.request.user, estado=True).select_related('usuario')
        return filtrar_por_entidad(qs, self.request.query_params)

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        serializer = self.get_serializer(data=data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save(usuario=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        instance.estado = False
        instance.eliminado_en = timezone.now()
        instance.save()
