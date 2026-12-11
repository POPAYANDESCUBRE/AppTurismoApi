from django.apps import apps
from django.test.runner import DiscoverRunner


class SqliteTestRunner(DiscoverRunner):
    """
    Algunos modelos usan db_table con esquema ('app"."Tabla' o 'app.Tabla'), válido en
    PostgreSQL pero no en SQLite. Para los tests se aplanan a 'app_Tabla'.
    """

    def setup_databases(self, **kwargs):
        for model in apps.get_models(include_auto_created=True):
            model._meta.db_table = model._meta.db_table.replace('"', '').replace('.', '_')
        return super().setup_databases(**kwargs)
