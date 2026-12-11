from django.conf import settings
from django.core.checks import Tags, Warning, register


@register(Tags.security, deploy=True)
def correo_configurado(app_configs, **kwargs):
    """Sin servidor SMTP, la recuperación de contraseña responde bien pero no llega ningún correo."""
    if not settings.EMAIL_BACKEND.endswith('smtp.EmailBackend') or settings.EMAIL_HOST not in ('', 'localhost'):
        return []
    return [Warning(
        'No hay servidor de correo configurado: la recuperación de contraseña no enviará correos.',
        hint='Define EMAIL_HOST, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD y DEFAULT_FROM_EMAIL.',
        id='usuarios.W001',
    )]
