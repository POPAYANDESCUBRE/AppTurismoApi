from django.conf import settings
from django.core.checks import Tags, Warning, register


def hay_correo_saliente():
    """False si el backend es SMTP pero no hay servidor (EMAIL_HOST vacío o localhost, que en
    Railway no existe). Los backends de consola, memoria o archivo cuentan como configurados."""
    return (not settings.EMAIL_BACKEND.endswith('smtp.EmailBackend')
            or settings.EMAIL_HOST not in ('', 'localhost'))


@register(Tags.security, deploy=True)
def correo_configurado(app_configs, **kwargs):
    """Sin servidor SMTP no se puede recuperar la contraseña (la API responde 503)."""
    if hay_correo_saliente():
        return []
    return [Warning(
        'No hay servidor de correo configurado: la recuperación de contraseña responderá 503.',
        hint='Define EMAIL_HOST, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD y DEFAULT_FROM_EMAIL.',
        id='usuarios.W001',
    )]
