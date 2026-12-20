from django.contrib.contenttypes.models import ContentType
from rest_framework import serializers
from apps.gestiones.models import RedSocial, EnlaceRedSocial, ValoracionComentario, Favorito
from apps.restaurantes.models import Restaurante
from apps.lugaresturisticos.models import LugarTuristico
from apps.alojamientos.models import Alojamiento
from apps.eventos.models import Evento
from apps.noticias.models import Noticia

MODEL_MAPPING = {
    'restaurante': Restaurante,
    'lugarturistico': LugarTuristico,
    'alojamiento': Alojamiento,
    'evento': Evento,
    'noticia': Noticia,
}

MAX_TEXTO_COMENTARIO = 2000


def resolver_entidad(data, partial=False):
    """Convierte `tipo_entidad` + `id_entidad` en content_type + object_id.

    Usado por favoritos, historial, valoraciones y enlaces. `id_entidad` debe ser >= 1 (antes un 0
    se saltaba la validación y la inserción fallaba con un 500) y la entidad debe existir.
    En una actualización parcial se pueden omitir los dos, pero no enviar solo uno.
    """
    tipo = data.pop('tipo_entidad', None)
    id_ent = data.pop('id_entidad', None)
    if tipo is None and id_ent is None and partial:
        return data
    if tipo is None or id_ent is None:
        raise serializers.ValidationError('tipo_entidad e id_entidad van siempre juntos.')
    model_class = MODEL_MAPPING[tipo]
    if not model_class.objects.filter(id=id_ent).exists():
        raise serializers.ValidationError(f"No existe un {tipo} con el ID {id_ent}.")
    data['content_type'] = ContentType.objects.get_for_model(model_class)
    data['object_id'] = id_ent
    return data


class RedSocialSerializer(serializers.ModelSerializer):
    class Meta:
        model = RedSocial
        fields = ['id', 'nombre', 'icono_url', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')


class EnlaceRedSocialSerializer(serializers.ModelSerializer):
    tipo_entidad = serializers.ChoiceField(choices=list(MODEL_MAPPING.keys()), write_only=True)
    id_entidad = serializers.IntegerField(write_only=True, min_value=1)

    class Meta:
        model = EnlaceRedSocial
        fields = [
            'id', 'red_social', 'url_perfil', 
            'tipo_entidad', 'id_entidad',
            'fecha_creacion', 'fecha_actualizacion', 'estado'
        ]
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado')

    def validate(self, data):
        return resolver_entidad(data, partial=self.partial)


def nombre_publico(usuario):
    """"Ana M." a partir de nombre "ana maría" y apellido "Muñoz"; None sin nombre."""
    if usuario is None:
        return None
    nombre = (usuario.nombre or '').strip().split()
    if not nombre:
        return None
    apellido = (usuario.apellido or '').strip()
    inicial = f' {apellido[0].upper()}.' if apellido else ''
    return nombre[0][:30].capitalize() + inicial


class ValoracionComentarioSerializer(serializers.ModelSerializer):
    tipo_entidad = serializers.ChoiceField(choices=list(MODEL_MAPPING.keys()), write_only=True)
    # El modelo es TextField sin límite: sin esto se aceptaban comentarios de cientos de KB
    texto = serializers.CharField(max_length=MAX_TEXTO_COMENTARIO, allow_blank=True, default='', trim_whitespace=True)
    id_entidad = serializers.IntegerField(write_only=True, min_value=1)
    # Nombre público del autor en las reseñas: "Nombre I." (nunca el correo ni el apellido completo).
    # Lo anuncia la política de privacidad. None si la cuenta no tiene nombre o ya no existe.
    autor = serializers.SerializerMethodField()

    class Meta:
        model = ValoracionComentario
        fields = [
            'id', 'usuario', 'autor', 'tipo_entidad', 'id_entidad',
            'texto', 'valoracion', 'interacciones',
            'fecha_creacion', 'fecha_actualizacion', 'estado',
        ]
        read_only_fields = ('usuario', 'fecha_creacion', 'fecha_actualizacion', 'estado', 'interacciones')

    def get_autor(self, obj) -> str | None:
        return nombre_publico(obj.usuario)

    def validate(self, data):
        return resolver_entidad(data, partial=self.partial)


class FavoritoSerializer(serializers.ModelSerializer):
    #WRITE: Para crear favoritos
    tipo_entidad = serializers.ChoiceField(choices=list(MODEL_MAPPING.keys()), write_only=True)
    id_entidad = serializers.IntegerField(write_only=True, min_value=1)
    
    #Read: Para mostrar favoritos
    tipo_entidad_display = serializers.SerializerMethodField(read_only=True)
    id_entidad_display = serializers.IntegerField(source='object_id', read_only=True)

    class Meta:
        model = Favorito
        fields = [
            'id', 'usuario', 'tipo_entidad', 'id_entidad', 'tipo_entidad_display', 'id_entidad_display',
            'fecha_creacion', 'fecha_actualizacion', 'estado',
        ]
        read_only_fields = ('usuario', 'fecha_creacion', 'fecha_actualizacion', 'estado')

    def validate(self, data):
        data = resolver_entidad(data, partial=self.partial)
        request = self.context.get('request')
        # `usuario` es de solo lectura, así que DRF no aplica el unique_together del modelo:
        # un favorito repetido llegaba a la base de datos y respondía 500.
        if request and 'object_id' in data and Favorito.objects.filter(
                usuario=request.user, content_type=data['content_type'], object_id=data['object_id']).exists():
            raise serializers.ValidationError('Ya está en tus favoritos.')
        return data

    def get_tipo_entidad_display(self, obj) -> str | None:
        content_type = obj.content_type
        for key, model_class in MODEL_MAPPING.items():
            if content_type.model_class() == model_class:
                return key
        return None
