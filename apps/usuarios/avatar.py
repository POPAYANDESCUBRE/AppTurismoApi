"""
Foto de perfil (`POST/DELETE /me/avatar/`).

La app envía la foto al backend (multipart) y el backend la guarda en el almacenamiento por defecto:
Cloudflare R2 en producción si están las variables R2_* (core/almacenamiento.py) o el disco local.
No se usan URLs prefirmadas para subir directamente a R2 porque así el servidor puede, antes de publicar:
- comprobar que es una imagen de verdad (Pillow) y no demasiado grande;
- corregir la orientación y **quitar los metadatos** (una foto de móvil puede llevar las coordenadas GPS
  de la casa del usuario);
- recortarla a un cuadrado de LADO px en JPEG.

El nombre es aleatorio (`media/avatares/<uuid>.jpg`): no revela el id del usuario y cada foto nueva tiene
una URL nueva, así que ninguna caché (CDN o la de la app) enseña la anterior. Las URLs son públicas sin
firma, como el resto de imágenes. La foto anterior se borra al subir otra, al quitarla y al borrar la cuenta.
"""
import io
import re
import uuid
from urllib.parse import urlparse

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps, UnidentifiedImageError

CARPETA = 'media/avatares/'
LADO = 512
CALIDAD_JPEG = 85
MAX_BYTES = 10 * 1024 * 1024    # 10 MB: cabe cualquier foto de móvil sin reducir
MAX_PIXELES = 50_000_000        # ~ 8000×6000; por encima, posible "bomba de descompresión"

_NOMBRE_PROPIO = re.compile(r'media/avatares/[0-9a-f]{32}\.jpg')


class AvatarInvalido(ValueError):
    pass


def procesar_avatar(archivo):
    """Devuelve los bytes JPEG (LADO×LADO, sin metadatos) de la foto subida. Lanza AvatarInvalido."""
    if archivo.size > MAX_BYTES:
        raise AvatarInvalido('La imagen supera los 10 MB.')
    try:
        imagen = Image.open(archivo)
        ancho, alto = imagen.size  # solo lee la cabecera
        if ancho * alto > MAX_PIXELES:
            raise AvatarInvalido('La imagen es demasiado grande.')
        imagen.load()
    except AvatarInvalido:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as error:
        raise AvatarInvalido('El archivo no es una imagen válida.') from error

    imagen = ImageOps.exif_transpose(imagen)  # aplica la rotación y descarta el EXIF
    if imagen.mode in ('RGBA', 'LA', 'P'):
        imagen = imagen.convert('RGBA')
        fondo = Image.new('RGB', imagen.size, (255, 255, 255))  # sin esto, lo transparente sale negro
        fondo.paste(imagen, mask=imagen.getchannel('A'))
        imagen = fondo
    else:
        imagen = imagen.convert('RGB')
    imagen = ImageOps.fit(imagen, (LADO, LADO), Image.Resampling.LANCZOS)  # recorte centrado

    salida = io.BytesIO()
    imagen.save(salida, format='JPEG', quality=CALIDAD_JPEG, optimize=True, progressive=True)
    return salida.getvalue()


def nombre_guardado(avatar_url):
    """Nombre en el almacenamiento si la URL es una foto subida por la app; None si no (o vacía)."""
    if not avatar_url:
        return None
    ruta = urlparse(avatar_url).path
    indice = ruta.find(CARPETA)
    if indice < 0:
        return None
    nombre = ruta[indice:]
    return nombre if _NOMBRE_PROPIO.fullmatch(nombre) else None


def borrar_archivo(avatar_url):
    """Borra del almacenamiento la foto de esa URL si es nuestra. No falla si ya no existe."""
    nombre = nombre_guardado(avatar_url)
    if nombre:
        default_storage.delete(nombre)


def guardar_avatar(usuario, archivo, request=None):
    """Procesa y guarda la foto, actualiza `avatar_url` y borra la anterior. Lanza AvatarInvalido."""
    contenido = procesar_avatar(archivo)
    nombre = default_storage.save(f'{CARPETA}{uuid.uuid4().hex}.jpg', ContentFile(contenido))
    url = default_storage.url(nombre)
    if not url.startswith(('http://', 'https://')) and request is not None:
        url = request.build_absolute_uri(url)  # disco local: /media/... → URL completa para la app
    anterior = usuario.avatar_url
    usuario.avatar_url = url
    usuario.save(update_fields=['avatar_url', 'fecha_actualizacion'])
    borrar_archivo(anterior)
    return usuario


def quitar_avatar(usuario):
    anterior = usuario.avatar_url
    usuario.avatar_url = ''
    usuario.save(update_fields=['avatar_url', 'fecha_actualizacion'])
    borrar_archivo(anterior)
    return usuario
