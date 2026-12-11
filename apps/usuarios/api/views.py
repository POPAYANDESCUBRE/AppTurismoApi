from rest_framework import generics, permissions, status
from rest_framework.response import Response
from apps.gestiones.models import ValoracionComentario
from apps.usuarios.models import Usuario
from apps.usuarios.api.serializers import RegistroSerializer, UsuarioSerializer
from rest_framework.views import APIView
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.usuarios.api.throttles import LoginLockout, LoginRateThrottle, RegistroRateThrottle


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
            return Response(
                {"detail": "Demasiados intentos fallidos. Intenta de nuevo en 15 minutos."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(LoginLockout.BLOQUEO_SEGUNDOS)},
            )

        try:
            response = super().post(request, *args, **kwargs)
        except AuthenticationFailed:
            lockout.registrar_fallo()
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
        Borrado real de la cuenta y de sus datos personales (Ley 1581 de 2012 y política de
        Google Play). Favoritos, historial, notificaciones y preferencias caen en CASCADE;
        las reseñas son SET_NULL, así que se borran aquí explícitamente (una a una, para que
        la señal recalcule rating_avg/rating_count de cada lugar). El correo queda libre.
        """
        with transaction.atomic():
            for valoracion in ValoracionComentario.objects.filter(usuario=instance):
                valoracion.delete()
            instance.delete()
