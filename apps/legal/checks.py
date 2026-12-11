from django.core.checks import Warning, register, Tags

from .conf import campos_pendientes


@register(Tags.security, deploy=True)
def datos_legales_completos(app_configs, **kwargs):
    faltan = campos_pendientes()
    if not faltan:
        return []
    return [Warning(
        'Las páginas legales tienen datos del Responsable sin completar.',
        hint='Define estas variables de entorno antes de publicar en Play Store: ' + ', '.join(faltan),
        id='legal.W001',
    )]
