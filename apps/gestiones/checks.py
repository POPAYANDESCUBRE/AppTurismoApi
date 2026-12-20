from django.conf import settings
from django.core.checks import Tags, Warning, register


@register(Tags.security, deploy=True)
def almacenamiento_de_imagenes(app_configs, **kwargs):
    """BE-P8: en Railway el disco se borra en cada despliegue y Django no sirve /media/ con DEBUG=False."""
    backend = settings.STORAGES.get('default', {}).get('BACKEND', '')
    if not backend.endswith('FileSystemStorage'):
        return []
    return [Warning(
        'Las imágenes subidas se guardan en el disco del servidor: en Railway se borran en cada despliegue '
        'y con DEBUG=False no se sirven (la app las verá con error 404).',
        hint='Define R2_BUCKET, R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY y R2_PUBLIC_DOMAIN '
             '(core/almacenamiento.py) y sube las existentes con `python manage.py copiar_media --aplicar`.',
        id='gestiones.W001',
    )]
