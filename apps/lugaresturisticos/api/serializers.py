from apps.lugaresturisticos.models import LugarTuristico, ImagenLugar, EtiquetaLugar, TipoLugarTuristico
from rest_framework import serializers
from django.contrib.contenttypes.models import ContentType
from apps.gestiones.models import Favorito
from core.galeria import FotoGaleriaSerializer

class ImagenLugarSerializer(serializers.ModelSerializer):
    """Por la API se añaden fotos por enlace (`url`, solo administradores); desde el admin se suben archivos.
    Al leer, `url` es la del archivo (absoluta) o el enlace, y `miniatura` la versión pequeña si existe."""

    class Meta:
        model = ImagenLugar
        fields = ['id', 'lugar', 'url', 'orden', 'fecha_creacion']
        read_only_fields = ('fecha_creacion',)
        extra_kwargs = {'url': {'required': True, 'allow_blank': False}}

    def to_representation(self, obj):
        data = super().to_representation(obj)
        foto = FotoGaleriaSerializer(obj, context=self.context).data
        data['url'] = foto['url']
        data['miniatura'] = foto['miniatura']
        return data


class EtiquetaLugarSerializer(serializers.ModelSerializer):
    class Meta:
        model = EtiquetaLugar
        fields = ['id', 'lugar', 'etiqueta', 'fecha_creacion']
        read_only_fields = ('fecha_creacion',)


class TipoLugarTuristicoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoLugarTuristico
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class LugarTuristicoSerializer(serializers.ModelSerializer):
    tipo = serializers.SerializerMethodField()
    promedio_valoracion = serializers.FloatField(source='rating_avg', read_only=True)
    is_favorito = serializers.SerializerMethodField(method_name='get_is_favorito')

    class Meta:
        model = LugarTuristico
        fields = [
            'id', 'nombre', 'descripcion', 'tipo', 'latitud', 'longitud',
            'imagen', 'imagen_miniatura', 'direccion', 'hora_apertura', 'hora_cierre', 'telefono',
            'sitio_web', 'precio_entrada', 'is_favorito', 'promedio_valoracion',
            'rating_count',
        ]
        read_only_fields = ('promedio_valoracion', 'rating_count')

    def get_is_favorito(self, obj) -> bool:
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            content_type = ContentType.objects.get_for_model(LugarTuristico)
            return Favorito.objects.filter(
                usuario=request.user,
                content_type=content_type,
                object_id=obj.id,
                estado=True
            ).exists()
        return False

    def get_tipo(self, obj) -> dict | None:
        if obj.tipo_lugar_turistico:
            return {
                'id': obj.tipo_lugar_turistico.id,
                'nombre': obj.tipo_lugar_turistico.nombre
            }
        return None
