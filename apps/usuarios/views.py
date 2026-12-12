"""Páginas web (no API) de la cuenta: elegir una contraseña nueva desde el enlace del correo."""
import logging

from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from django.utils import translation
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from core.logging_estructurado import evento_seguridad


class EnEspanol:
    """Las páginas están en español: los errores de validación de Django también deben estarlo."""

    def dispatch(self, request, *args, **kwargs):
        with translation.override('es'):
            response = super().dispatch(request, *args, **kwargs)
            if hasattr(response, 'render'):
                response.render()
            return response


class RestablecerContrasenaView(EnEspanol, auth_views.PasswordResetConfirmView):
    template_name = 'usuarios/restablecer.html'
    success_url = reverse_lazy('cuenta_restablecer_listo')

    def form_valid(self, form):
        response = super().form_valid(form)
        # Cierra todas las sesiones abiertas en la app: si alguien conocía la contraseña
        # anterior, sus refresh tokens dejan de valer (los access caducan en 1 h).
        for token in OutstandingToken.objects.filter(user=form.user):
            BlacklistedToken.objects.get_or_create(token=token)
        evento_seguridad('contrasena_restablecida', nivel=logging.INFO, usuario_id=form.user.pk)
        return response


class RestablecerListoView(EnEspanol, auth_views.PasswordResetCompleteView):
    template_name = 'usuarios/restablecer_listo.html'
