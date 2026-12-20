from apps.usuarios.models import Idioma, Nacionalidad, TipoDeCuenta, TipoDocumento, Usuario
import datetime

from django.contrib.auth import password_validation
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
    # Obligatoria para cambiar la contraseña o el correo desde /me/: un access token robado
    # (válido 1 h) no debe bastar para quedarse la cuenta para siempre.
    password_actual = serializers.CharField(write_only=True, required=False)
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
                  'politica_aceptada_en', 'politica_version', 'password_actual']
        # avatar_url solo cambia con /me/avatar/: si se pudiera escribir, cualquiera pondría una URL
        # ajena (o un píxel de rastreo) y al borrar la cuenta no sabríamos qué archivo es suyo.
        read_only_fields = ('tipo_de_cuenta', 'fecha_creacion', 'fecha_actualizacion', 'is_active',
                            'politica_aceptada_en', 'politica_version', 'avatar_url')
        extra_kwargs = {
            'password': {'required': False},
            'nombre': {'required': False},
            'apellido': {'required': False}
        }
        
    def validate_password(self, value):
        # AUTH_PASSWORD_VALIDATORS (longitud, contraseñas comunes, solo números, parecida al correo)
        # solo los aplican los formularios de Django; DRF no: el registro aceptaba "1".
        candidato = self.instance or Usuario(correo=self.initial_data.get('correo', ''))
        password_validation.validate_password(value, candidato)
        return value

    def validate_correo(self, value):
        from apps.usuarios.managers import normalizar_correo
        value = normalizar_correo(value)
        otros = Usuario.objects.filter(correo__iexact=value)
        if self.instance is not None:
            otros = otros.exclude(pk=self.instance.pk)
        if otros.exists():
            # Misma clave "correo" que el error de unicidad de DRF: la app lo traduce igual
            raise serializers.ValidationError('Ya existe una cuenta con este correo.')
        return value

    def validate_fecha_nacimiento(self, value):
        if value and not (datetime.date(1900, 1, 1) <= value <= datetime.date.today()):
            raise serializers.ValidationError('Fecha de nacimiento no válida.')
        return value

    def validate(self, data):
        data = super().validate(data)
        if self.instance is not None:
            cambia_correo = 'correo' in data and data['correo'] != self.instance.correo
            if 'password' in data or cambia_correo:
                actual = data.get('password_actual') or ''
                if not self.instance.check_password(actual):
                    raise serializers.ValidationError(
                        {'password_actual': 'Escribe tu contraseña actual para cambiar la contraseña o el correo.'})
        data.pop('password_actual', None)
        return data

    def create(self, validated_data):
        validated_data.pop('password_actual', None)
        return Usuario.objects.create_user(**validated_data)

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        if password:
            # Como al restablecerla: las demás sesiones abiertas dejan de valer
            from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
            for token in OutstandingToken.objects.filter(user=instance):
                BlacklistedToken.objects.get_or_create(token=token)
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
