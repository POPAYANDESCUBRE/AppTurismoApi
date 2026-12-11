from apps.usuarios.models import Idioma, Nacionalidad, TipoDeCuenta, TipoDocumento, Usuario
from rest_framework import serializers

class IdiomaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Idioma
        fields = ['id', 'nombre', 'codigo', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        #campos de solo lectura
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado', )
        
class NacionalidadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Nacionalidad
        fields = ['id', 'nombre', 'codigo', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        #campos de solo lectura
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado',)

class TipoDeCuentaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoDeCuenta
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        #campos de solo lectura
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado', )

class TipoDocumentoSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoDocumento
        fields = ['id', 'nombre', 'fecha_creacion', 'fecha_actualizacion', 'estado']
        #campos de solo lectura
        read_only_fields = ('fecha_creacion', 'fecha_actualizacion', 'estado', )

class UsuarioSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    tipo_documento = serializers.PrimaryKeyRelatedField(
        queryset=TipoDocumento.objects.all() ,
        required=False,
        allow_null=True 
    )
    idioma = serializers.PrimaryKeyRelatedField(
        queryset=Idioma.objects.all(),
        required=False,
        allow_null=True
    )
    nacionalidad = serializers.PrimaryKeyRelatedField(
        queryset=Nacionalidad.objects.all(),
        required=False,
        allow_null=True
    )
    
    class Meta:
        model = Usuario
        fields = ['id', 'tipo_de_cuenta', 'tipo_documento', 'identificacion', 'correo', 'password', 'nombre', 'apellido', 'fecha_nacimiento', 'idioma', 'nacionalidad', 'avatar_url', 'fecha_creacion', 'fecha_actualizacion', 'is_active',
                  'politica_aceptada_en', 'politica_version']
        read_only_fields = ('tipo_de_cuenta', 'fecha_creacion', 'fecha_actualizacion', 'is_active',
                            'politica_aceptada_en', 'politica_version')
        extra_kwargs = {
            'password': {'required': False},
            'nombre': {'required': False},
            'apellido': {'required': False}
        }
        
    def create(self, validated_data):
        return Usuario.objects.create_user(**validated_data)

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class RegistroSerializer(UsuarioSerializer):
    """
    Registro: exige la aceptación expresa de la política de datos y deja constancia de cuándo
    y de qué versión se aceptó (el titular puede pedir prueba de su autorización).
    """
    acepta_politica = serializers.BooleanField(write_only=True)

    class Meta(UsuarioSerializer.Meta):
        fields = UsuarioSerializer.Meta.fields + ['acepta_politica']

    def validate_acepta_politica(self, value):
        if not value:
            raise serializers.ValidationError(
                'Debes aceptar la política de tratamiento de datos personales para crear la cuenta.'
            )
        return value

    def create(self, validated_data):
        from django.utils import timezone
        from apps.legal.conf import version_politica

        validated_data.pop('acepta_politica')
        validated_data['politica_aceptada_en'] = timezone.now()
        validated_data['politica_version'] = version_politica()
        return super().create(validated_data)
