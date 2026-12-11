from django.apps import AppConfig


class LegalConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.legal'
    verbose_name = 'Documentos legales'

    def ready(self):
        from . import checks  # noqa: F401  (registra el aviso de datos pendientes)
