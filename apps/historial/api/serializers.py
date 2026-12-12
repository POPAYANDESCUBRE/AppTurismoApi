from rest_framework import serializers
from apps.historial.models import HistorialNavegacion
from apps.gestiones.api.serializers import MODEL_MAPPING, resolver_entidad


class HistorialNavegacionSerializer(serializers.ModelSerializer):
    tipo_entidad = serializers.ChoiceField(choices=list(MODEL_MAPPING.keys()), write_only=True)
    id_entidad = serializers.IntegerField(write_only=True, min_value=1)

    class Meta:
        model = HistorialNavegacion
        fields = [
            'id', 'usuario', 'tipo_entidad', 'id_entidad', 'visto_en',
            'fecha_creacion', 'fecha_actualizacion', 'estado',
        ]
        read_only_fields = ('usuario', 'visto_en', 'fecha_creacion', 'fecha_actualizacion', 'estado')

    def validate(self, data):
        return resolver_entidad(data, partial=self.partial)
