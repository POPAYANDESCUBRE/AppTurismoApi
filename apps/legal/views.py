from django.conf import settings
from django.views.generic import TemplateView

from .conf import datos_responsable


class PaginaLegal(TemplateView):
    """Páginas públicas (sin login): Play Store exige que sean accesibles por URL."""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['r'] = datos_responsable()
        # La política de cookies lee la configuración real: no puede quedar desfasada
        ctx['cookies'] = {
            'sesion': settings.SESSION_COOKIE_NAME,
            'sesion_horas': settings.SESSION_COOKIE_AGE // 3600,
            'csrf': settings.CSRF_COOKIE_NAME,
            'csrf_hasta_cerrar': settings.CSRF_COOKIE_AGE is None,
        }
        return ctx
