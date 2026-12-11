from django.views.generic import TemplateView

from .conf import datos_responsable


class PaginaLegal(TemplateView):
    """Páginas públicas (sin login): Play Store exige que sean accesibles por URL."""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['r'] = datos_responsable()
        return ctx
