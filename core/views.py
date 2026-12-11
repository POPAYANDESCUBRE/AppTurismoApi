import logging

from django.db import connection
from django.http import JsonResponse

logger = logging.getLogger(__name__)


def health_check(request):
    """Lo usa Railway (healthcheckPath) para decidir si el despliegue está sano.

    Comprueba también la base de datos: un proceso que arranca pero no llega a
    PostgreSQL no debe recibir tráfico. Devuelve 503 sin detalles del error
    (la causa queda en los logs, no en una URL pública).
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        logger.exception("Health check: la base de datos no responde")
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok"})
