from core.galeria import FotoGaleriaSerializer
from rest_framework import serializers
from apps.alojamientos.models import TipoAlojamiento, TipoHabitacion, Alojamiento


class TipoAlojamientoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoAlojamiento
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class TipoHabitacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoHabitacion
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class AlojamientoSerializer(serializers.ModelSerializer):
    is_favorito = serializers.SerializerMethodField()
    tipo_alojamiento = TipoAlojamientoSerializer(read_only=True)
    tipo_habitacion = TipoHabitacionSerializer(read_only=True)
    promedio_valoracion = serializers.FloatField(source='rating_avg', read_only=True)

    class Meta:
        model = Alojamiento
        fields = [
            'id', 'nombre', 'descripcion', 'direccion', 'latitud', 'longitud',
            'imagen', 'imagen_miniatura', 'hora_apertura', 'hora_cierre', 'tipo_alojamiento', 'tipo_habitacion',
            'precio', 'capacidad_personas', 'telefono', 'sitio_web',
            'rating_avg', 'rating_count', 'promedio_valoracion', 'es_destacado', 'is_favorito',
            'fecha_creacion', 'fecha_actualizacion', 'estado',
        ]
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado', 'rating_avg', 'rating_count', 'promedio_valoracion')

    def get_is_favorito(self, obj) -> bool:
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            from django.contrib.contenttypes.models import ContentType
            from apps.gestiones.models import Favorito
            ct = ContentType.objects.get_for_model(obj)
            return Favorito.objects.filter(usuario=request.user, content_type=ct, object_id=obj.id).exists()
        return False


class AlojamientoDetalleSerializer(AlojamientoSerializer):
    """Detalle (retrieve): añade la galería de fotos, que los listados no necesitan."""
    imagenes = FotoGaleriaSerializer(many=True, read_only=True)

    class Meta(AlojamientoSerializer.Meta):
        fields = AlojamientoSerializer.Meta.fields + ['imagenes']
