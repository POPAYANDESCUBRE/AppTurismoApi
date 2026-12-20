from core.galeria import FotoGaleriaSerializer
from rest_framework import serializers
from apps.restaurantes.models import CategoriaMenu, Restaurante, Plato, TipoRestaurante


class CategoriaMenuSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategoriaMenu
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class TipoRestauranteSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoRestaurante
        fields = ['id', 'nombre']
        read_only_fields = ['id']


class RestauranteSerializer(serializers.ModelSerializer):
    is_favorito = serializers.SerializerMethodField()
    tipo_restaurante = TipoRestauranteSerializer(read_only=True)
    promedio_valoracion = serializers.FloatField(source='rating_avg', read_only=True)

    class Meta:
        model = Restaurante
        fields = [
            'id', 'nombre', 'tipo_restaurante', 'descripcion', 'direccion', 'latitud', 'longitud',
            'imagen', 'imagen_miniatura', 'hora_apertura', 'hora_cierre', 'telefono', 'sitio_web',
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
            return Favorito.objects.filter(usuario=request.user, content_type=ct, object_id=obj.id, estado=True).exists()
        return False


class PlatoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plato
        fields = [
            'id', 'restaurante', 'categoria', 'nombre', 'descripcion',
            'precio', 'disponible', 'imagen', 'imagen_miniatura',
            'fecha_creacion', 'fecha_actualizacion', 'estado',
        ]
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class RestauranteDetalleSerializer(RestauranteSerializer):
    """Detalle (retrieve): añade la galería de fotos, que los listados no necesitan."""
    imagenes = FotoGaleriaSerializer(many=True, read_only=True)

    class Meta(RestauranteSerializer.Meta):
        fields = RestauranteSerializer.Meta.fields + ['imagenes']
