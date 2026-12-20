from rest_framework import generics, permissions, status
from rest_framework.response import Response
from apps.usuarios.borrado import borrar_cuenta
from apps.usuarios.models import Usuario
from apps.usuarios.api.serializers import RegistroSerializer, UsuarioSerializer
from rest_framework.views import APIView
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView

import logging

from apps.usuarios.api.throttles import AvatarRateThrottle, LoginLockout, LoginRateThrottle, RegistroRateThrottle
from apps.usuarios.avatar import AvatarInvalido, guardar_avatar, quitar_avatar
from rest_framework.parsers import MultiPartParser
from drf_spectacular.utils import extend_schema
from core.logging_estructurado import evento_seguridad, huella_cuenta


class RegistroView(generics.CreateAPIView):
    queryset = Usuario.objects.all()
    serializer_class = RegistroSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [RegistroRateThrottle, AnonRateThrottle]


class LoginView(TokenObtainPairView):
    """Login JWT con rate limiting por IP y bloqueo temporal tras intentos fallidos."""
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        correo = request.data.get(self.get_serializer_class().username_field, '')
        ip = LoginRateThrottle().get_ident(request)
        lockout = LoginLockout(str(correo), ip)

        # Misma respuesta exista o no la cuenta, para no permitir enumerar correos
        if lockout.esta_bloqueado():
            evento_seguridad('login_bloqueado', cuenta=huella_cuenta(str(correo)))
            return Response(
                {"detail": "Demasiados intentos fallidos. Intenta de nuevo en 15 minutos."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(LoginLockout.BLOQUEO_SEGUNDOS)},
            )

        try:
            response = super().post(request, *args, **kwargs)
        except AuthenticationFailed:
            lockout.registrar_fallo()
            evento_seguridad('login_fallido', cuenta=huella_cuenta(str(correo)))
            raise

        lockout.reiniciar()
        return response


class CurrentUserView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = UsuarioSerializer
    # Permission is globally IsAuthenticated, but let's be explicit
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user

    def perform_destroy(self, instance):
        """
        Borrado real de la cuenta y de sus datos personales (ver apps/usuarios/borrado.py).
        El evento `cuenta_eliminada` del log es lo que usa `reaplicar_borrados` tras restaurar una copia.
        """
        usuario_id = instance.pk
        borrar_cuenta(instance)
        evento_seguridad('cuenta_eliminada', nivel=logging.INFO, usuario_id=usuario_id)


class AvatarView(APIView):
    """
    Foto de perfil del usuario (apps/usuarios/avatar.py).

    POST multipart con el campo `imagen` (JPEG, PNG o WebP, hasta 10 MB): la recorta a 512×512 sin
    metadatos, la guarda (R2 en producción) y responde con el usuario (`avatar_url` nueva).
    DELETE: quita la foto. En los dos casos se borra el archivo anterior.
    """
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser]
    throttle_classes = [AvatarRateThrottle]

    @extend_schema(
        request={'multipart/form-data': {'type': 'object', 'properties': {'imagen': {'type': 'string', 'format': 'binary'}},
                                         'required': ['imagen']}},
        responses=UsuarioSerializer,
        description='Sube la foto de perfil (JPEG, PNG o WebP, hasta 10 MB). Se guarda recortada a 512×512 y sin metadatos.')
    def post(self, request):
        archivo = request.FILES.get('imagen')
        if archivo is None:
            return Response({'imagen': ['Falta la imagen.']}, status=status.HTTP_400_BAD_REQUEST)
        try:
            usuario = guardar_avatar(request.user, archivo, request)
        except AvatarInvalido as error:
            return Response({'imagen': [str(error)]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(UsuarioSerializer(usuario).data)

    @extend_schema(request=None, responses=UsuarioSerializer, description='Quita la foto de perfil.')
    def delete(self, request):
        return Response(UsuarioSerializer(quitar_avatar(request.user)).data)
