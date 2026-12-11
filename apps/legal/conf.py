"""
Datos del Responsable del tratamiento (Ley 1581 de 2012, Decreto 1377 de 2013).

Se configuran con variables de entorno en el despliegue. Mientras falten, las páginas muestran
"[POR COMPLETAR: ...]" y `manage.py check --deploy` emite el aviso legal.W001.
"""
import os

PENDIENTE = '[POR COMPLETAR'

CAMPOS = {
    'responsable': ('LEGAL_RESPONSABLE', 'nombre completo o razón social'),
    'identificacion': ('LEGAL_IDENTIFICACION', 'cédula o NIT'),
    'correo': ('LEGAL_CORREO', 'correo para solicitudes de datos personales'),
    'direccion': ('LEGAL_DIRECCION', 'dirección física'),
    'ciudad': ('LEGAL_CIUDAD', 'ciudad'),
    'telefono': ('LEGAL_TELEFONO', 'teléfono de contacto'),
    'vigencia': ('LEGAL_VIGENCIA', 'fecha de entrada en vigor, p. ej. 1 de enero de 2027'),
    'retencion_backups': ('LEGAL_RETENCION_BACKUPS_DIAS', 'días que se guardan las copias de seguridad'),
}


def datos_responsable():
    return {
        clave: os.environ.get(env, '').strip() or f'{PENDIENTE}: {descripcion}]'
        for clave, (env, descripcion) in CAMPOS.items()
    }


def campos_pendientes():
    return [env for env, _ in CAMPOS.values() if not os.environ.get(env, '').strip()]


def version_politica():
    """Identifica la versión aceptada: su fecha de vigencia configurada."""
    return os.environ.get('LEGAL_VIGENCIA', '').strip() or 'sin-vigencia-configurada'
