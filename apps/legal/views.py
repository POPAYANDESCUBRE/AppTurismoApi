from django.conf import settings
from django.views.generic import TemplateView

from core.idioma import POR_DEFECTO, ConIdioma

from .conf import datos_responsable


class PaginaLegal(ConIdioma, TemplateView):
    """
    Páginas públicas (sin login): Play Store exige que sean accesibles por URL.
    En español `legal/<pagina>.html` (texto de referencia); en inglés y francés, `legal/<idioma>/<pagina>.html`.
    """

    def get_template_names(self):
        nombre = self.template_name
        if self.idioma == POR_DEFECTO:
            return [nombre]
        return [nombre.replace('legal/', f'legal/{self.idioma}/', 1)]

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
