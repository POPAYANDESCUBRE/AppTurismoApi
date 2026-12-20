"""
Recuperación de contraseña.

1. La app envía el correo a POST /api/v1/auth/forgot-password/.
2. Si la cuenta existe y está activa, se envía un correo con un enlace de un solo uso a una página
   web del propio backend (/cuenta/restablecer/...), donde se elige la nueva contraseña. Así no
   hacen falta deep links ni copiar códigos a mano en la app.

Seguridad:
- La respuesta es SIEMPRE la misma (exista o no el correo): no permite averiguar qué correos
  están registrados.
- El token es el de Django (`default_token_generator`): no se guarda en ningún sitio, caduca a
  las PASSWORD_RESET_TIMEOUT segundos y deja de valer en cuanto la contraseña cambia o se usa.
- Límite por IP (throttle `recuperar`) y por cuenta (MAX_CORREOS_POR_CUENTA por hora), para que
  nadie pueda inundar de correos el buzón de otra persona.
- Sin servidor de correo configurado responde 503 a cualquier correo (RISK-010): antes decía
  "recibirás un enlace" y no llegaba nada. Como la respuesta no depende del correo, no revela
  si la cuenta existe. Si el servidor está configurado pero un envío falla, Django lo registra y
  la respuesta sigue siendo la misma (devolver un error solo en ese caso sí lo revelaría).
"""
import hashlib
import logging

from django.contrib.auth.forms import PasswordResetForm
from django.core.cache import cache
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.usuarios.api.throttles import RecuperarContrasenaRateThrottle
from apps.usuarios.checks import hay_correo_saliente
from core.idioma import POR_DEFECTO, idioma_de, sufijo_lang
from core.logging_estructurado import evento_seguridad, huella_cuenta

MENSAJE = ('Si el correo está registrado, recibirás un enlace para crear una contraseña nueva. '
           'Revisa también la carpeta de spam.')

SIN_CORREO = ('La recuperación de contraseña no está disponible en este momento. '
              'Inténtalo más tarde.')

MAX_CORREOS_POR_CUENTA = 3
VENTANA_SEGUNDOS = 60 * 60


class ForgotPasswordSerializer(serializers.Serializer):
    correo = serializers.EmailField()


def _cupo_disponible(correo):
    """True si aún se pueden enviar correos de recuperación a esta dirección en esta hora."""
    clave = 'recuperar_correo:' + hashlib.sha256(correo.strip().lower().encode()).hexdigest()
    cache.add(clave, 0, VENTANA_SEGUNDOS)
    try:
        enviados = cache.incr(clave)
    except ValueError:  # la clave caducó entre add() e incr()
        cache.set(clave, 1, VENTANA_SEGUNDOS)
        enviados = 1
    return enviados <= MAX_CORREOS_POR_CUENTA


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [RecuperarContrasenaRateThrottle]
    serializer_class = ForgotPasswordSerializer

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        correo = serializer.validated_data['correo']

        if not hay_correo_saliente():
            # ERROR: con Sentry activo llega como incidencia (hay que configurar EMAIL_*)
            evento_seguridad('recuperacion_sin_servidor_correo', nivel=logging.ERROR)
            return Response({'detail': SIN_CORREO}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        if not _cupo_disponible(correo):
            evento_seguridad('recuperacion_limite_cuenta', cuenta=huella_cuenta(correo))
        else:
            evento_seguridad('recuperacion_solicitada', nivel=logging.INFO, cuenta=huella_cuenta(correo))
            form = PasswordResetForm(data={'email': correo})
            # Correo y página en el idioma de la app (Accept-Language); el enlace lleva ?lang=
            idioma = idioma_de(request)
            carpeta = 'usuarios/' if idioma == POR_DEFECTO else f'usuarios/{idioma}/'
            if form.is_valid():
                # Solo envía si hay un usuario activo con ese correo y contraseña utilizable.
                # Si el envío falla, Django lo registra en el log (sin el correo) y seguimos.
                form.save(
                    request=request,
                    use_https=request.is_secure(),
                    subject_template_name=carpeta + 'recuperar_asunto.txt',
                    email_template_name=carpeta + 'recuperar_correo.txt',
                    extra_email_context={'lang': sufijo_lang(idioma)},
                )

        return Response({'message': MENSAJE}, status=status.HTTP_200_OK)
