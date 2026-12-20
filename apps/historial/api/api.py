from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.contenttypes.models import ContentType
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.gestiones.models import Favorito
from apps.lugaresturisticos.models import LugarTuristico
from apps.historial.models import HistorialNavegacion
from .serializers import HistorialNavegacionSerializer


# Los días se cuentan en hora local de Popayán, no en UTC
ZONA_LOCAL = ZoneInfo('America/Bogota')


class HistorialNavegacionViewset(viewsets.ModelViewSet):
    serializer_class = HistorialNavegacionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):  # esquema de /api/docs/ (usuario anónimo)
            return HistorialNavegacion.objects.none()
        return HistorialNavegacion.objects.filter(usuario=self.request.user, estado=True)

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

    @action(detail=False, methods=['get'])
    def resumen(self, request):
        """
        Estadísticas del historial calculadas sobre TODOS los registros (no solo una página).

        ?anio=YYYY filtra por año (hora de Colombia). Respuesta:
        {"dias_totales": int, "lugares_visitados": int, "favoritos": int}
        """
        qs = self.get_queryset()
        anio = request.query_params.get('anio')
        if anio:
            try:
                anio = int(anio)
                inicio = datetime(anio, 1, 1, tzinfo=ZONA_LOCAL)
                fin = datetime(anio + 1, 1, 1, tzinfo=ZONA_LOCAL)
            except ValueError:
                return Response({'detail': 'anio inválido'}, status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(visto_en__gte=inicio, visto_en__lt=fin)

        tipo_lugar = ContentType.objects.get_for_model(LugarTuristico)
        dias = qs.annotate(dia=TruncDate('visto_en', tzinfo=ZONA_LOCAL)).values('dia').distinct().count()
        lugares = qs.filter(content_type=tipo_lugar).values('object_id').distinct().count()
        favoritos = Favorito.objects.filter(
            usuario=request.user, estado=True, content_type=tipo_lugar
        ).count()
        return Response({'dias_totales': dias, 'lugares_visitados': lugares, 'favoritos': favoritos})
