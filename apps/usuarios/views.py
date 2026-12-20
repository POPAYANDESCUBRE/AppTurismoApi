"""Páginas web (no API) de la cuenta: elegir una contraseña nueva desde el enlace del correo."""
import logging

from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from core.idioma import ConIdioma
from core.logging_estructurado import evento_seguridad


class RestablecerContrasenaView(ConIdioma, auth_views.PasswordResetConfirmView):
    # Django redirige del enlace con el token a otra URL y se pierde el ?lang= del correo
    recordar_idioma = True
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


class RestablecerListoView(ConIdioma, auth_views.PasswordResetCompleteView):
    recordar_idioma = True
    template_name = 'usuarios/restablecer_listo.html'
