"""
Almacenamiento de las imágenes subidas en producción (BE-P8): Cloudflare R2, compatible con S3.

El disco del servicio web de Railway se borra en cada despliegue y Django no sirve `/media/` con
DEBUG=False, así que en producción las imágenes (`ImageField` de lugares, restaurantes, platos,
alojamientos y eventos) deben vivir fuera. Con las variables R2_* las guarda y las sirve R2 a través de
un dominio público (idealmente propio, p. ej. `cdn.popayandescubre.com`, que pasa por la CDN de
Cloudflare: checklist #37). Sin ellas se usa el disco local y `check --deploy` avisa (gestiones.W001).

Variables (todas obligatorias si se define R2_BUCKET; si falta alguna el arranque falla):
- R2_BUCKET: nombre del bucket.
- R2_ACCOUNT_ID: id de la cuenta de Cloudflare (forma el endpoint <id>.r2.cloudflarestorage.com).
- R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY: token de API de R2 con permiso de lectura y escritura
  solo sobre ese bucket.
- R2_PUBLIC_DOMAIN: dominio público del bucket, sin https:// (dominio propio conectado al bucket o,
  solo para pruebas, el `pub-….r2.dev`, que tiene límites de uso).

Las URLs son públicas y sin firma (las imágenes son contenido público de la app). Los nombres no se
sobrescriben: si ya existe uno igual, Django añade un sufijo.
"""
from django.core.exceptions import ImproperlyConfigured

OBLIGATORIAS = ('R2_ACCOUNT_ID', 'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_PUBLIC_DOMAIN')

# Un día: una miniatura regenerada puede reutilizar el nombre de la anterior, así que no se marca
# como inmutable; la app guarda además su propia copia en disco.
CACHE_CONTROL = 'public, max-age=86400'


def _limpiar_dominio(valor):
    dominio = valor.strip()
    for prefijo in ('https://', 'http://'):
        if dominio.lower().startswith(prefijo):
            dominio = dominio[len(prefijo):]
    return dominio.rstrip('/')


def configuracion_r2(env):
    """Entrada de `STORAGES['default']` para R2, o None si no se ha configurado (sin R2_BUCKET)."""
    bucket = env.get('R2_BUCKET', '').strip()
    if not bucket:
        return None
    faltan = [nombre for nombre in OBLIGATORIAS if not env.get(nombre, '').strip()]
    if faltan:
        raise ImproperlyConfigured(f"R2_BUCKET está definido pero faltan: {', '.join(faltan)}")
    dominio = _limpiar_dominio(env['R2_PUBLIC_DOMAIN'])
    if not dominio or '/' in dominio:
        raise ImproperlyConfigured('R2_PUBLIC_DOMAIN debe ser solo el dominio, p. ej. cdn.popayandescubre.com')
    return {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'bucket_name': bucket,
            'endpoint_url': f"https://{env['R2_ACCOUNT_ID'].strip()}.r2.cloudflarestorage.com",
            'access_key': env['R2_ACCESS_KEY_ID'].strip(),
            'secret_key': env['R2_SECRET_ACCESS_KEY'].strip(),
            'region_name': 'auto',
            'signature_version': 's3v4',
            'custom_domain': dominio,
            'url_protocol': 'https:',
            'querystring_auth': False,
            'file_overwrite': False,
            'default_acl': None,  # R2 no usa ACL: el acceso público lo da el dominio del bucket
            'object_parameters': {'CacheControl': CACHE_CONTROL},
        },
    }
