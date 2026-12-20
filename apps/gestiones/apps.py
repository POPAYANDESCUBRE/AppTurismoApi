from django.apps import AppConfig


class GestionesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.gestiones'

    def ready(self):
        import apps.gestiones.signals
        from . import checks  # noqa: F401  (aviso si las imágenes no tienen almacenamiento de producción)
