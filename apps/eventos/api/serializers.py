from core.galeria import FotoGaleriaSerializer
from rest_framework import serializers
from apps.eventos.models import TipoEvento, Evento


class TipoEventoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoEvento
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class TipoEventoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoEvento
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class EventoSerializer(serializers.ModelSerializer):
    tipo_evento = serializers.SerializerMethodField()
    promedio_valoracion = serializers.FloatField(source='rating_avg', read_only=True)
    is_favorito = serializers.SerializerMethodField()

    class Meta:
        model = Evento
        fields = [
            'id', 'nombre', 'descripcion', 'tipo_evento', 'fecha_inicio', 'fecha_fin',
            'direccion', 'latitud', 'longitud', 'imagen', 'imagen_miniatura', 'hora_apertura', 'hora_cierre',
            'precio', 'es_gratuito', 'cupo_maximo', 'rating_count', 'promedio_valoracion',
            'is_favorito', 'es_destacado',
        ]
        read_only_fields = ('promedio_valoracion', 'rating_count')

    def get_tipo_evento(self, obj) -> dict | None:
        if obj.tipo_evento:
            return {
                'id': obj.tipo_evento.id,
                'nombre': obj.tipo_evento.nombre
            }
        return None

    def get_is_favorito(self, obj) -> bool:
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            from django.contrib.contenttypes.models import ContentType
            from apps.gestiones.models import Favorito
            ct = ContentType.objects.get_for_model(obj)
            return Favorito.objects.filter(usuario=request.user, content_type=ct, object_id=obj.id, estado=True).exists()
        return False


class EventoDetalleSerializer(EventoSerializer):
    """Detalle (retrieve): añade la galería de fotos, que los listados no necesitan."""
    imagenes = FotoGaleriaSerializer(many=True, read_only=True)

    class Meta(EventoSerializer.Meta):
        fields = EventoSerializer.Meta.fields + ['imagenes']
