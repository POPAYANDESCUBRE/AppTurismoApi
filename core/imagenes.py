"""
Imágenes subidas desde el admin (checklist #16 y #18).

Al guardar una imagen nueva:
- se corrige la orientación según el EXIF y se **eliminan los metadatos** (una foto de móvil puede
  llevar las coordenadas GPS de donde se tomó, el modelo de cámara, la fecha…);
- se limita a MAX_LADO px por el lado mayor (había originales de 5000×2813 y 5,7 MB);
- se genera una miniatura de MINI_LADO px para listas y tarjetas pequeñas.

Formato: JPEG; si la imagen tiene transparencia se mantiene PNG (un logo sobre fondo transparente
quedaría con fondo negro en JPEG). Funciona con cualquier `storage` de Django, así que sirve igual
en local y con el almacenamiento de producción que se elija (BE-P8).
"""
import io
import logging
import os

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

MAX_LADO = 1600
MINI_LADO = 640  # tarjetas de hasta ~200 dp en pantallas 3x
CALIDAD_JPEG = 82


def _tiene_transparencia(imagen):
    return imagen.mode in ('RGBA', 'LA') or (imagen.mode == 'P' and 'transparency' in imagen.info)


def _codificar(imagen, lado, transparente):
    copia = imagen.copy()
    copia.thumbnail((lado, lado), Image.Resampling.LANCZOS)  # nunca amplía
    salida = io.BytesIO()
    if transparente:
        copia.save(salida, format='PNG', optimize=True)
        return salida.getvalue(), 'png'
    copia.convert('RGB').save(salida, format='JPEG', quality=CALIDAD_JPEG, optimize=True, progressive=True)
    return salida.getvalue(), 'jpg'


def generar_versiones(origen):
    """Lee una imagen (archivo o bytes) y devuelve ((bytes, ext) normal, (bytes, ext) miniatura).

    Lanza ValueError si no es una imagen válida.
    """
    try:
        imagen = Image.open(origen)
        imagen.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError('El archivo no es una imagen válida.') from error
    imagen = ImageOps.exif_transpose(imagen)  # aplica la rotación y descarta el EXIF
    transparente = _tiene_transparencia(imagen)
    if not transparente and imagen.mode not in ('RGB', 'L'):
        imagen = imagen.convert('RGB')
    return _codificar(imagen, MAX_LADO, transparente), _codificar(imagen, MINI_LADO, transparente)


def _nombre(original, ext, sufijo=''):
    base = os.path.splitext(os.path.basename(original))[0]
    return f'{base}{sufijo}.{ext}'


def procesar_imagen(instancia, campo='imagen', campo_mini='imagen_miniatura', forzar=False, borrar_original=False):
    """Optimiza `instancia.<campo>` y rellena `instancia.<campo_mini>`. No guarda la instancia.

    Sin `forzar`, solo actúa si la imagen se acaba de asignar (subida nueva) o si falta la
    miniatura. Con `forzar` también reescribe una imagen ya guardada; `borrar_original` elimina
    entonces el archivo anterior (lo usa el comando `optimizar_imagenes`). Devuelve True si cambió algo.
    """
    archivo = getattr(instancia, campo)
    mini = getattr(instancia, campo_mini)
    if not archivo:
        if mini:
            setattr(instancia, campo_mini, None)
            return True
        return False

    nueva = not getattr(archivo, '_committed', True)
    if not (nueva or forzar or not mini):
        return False

    try:
        archivo.open('rb')
        try:
            archivo.seek(0)
            (normal, ext), (pequena, ext_mini) = generar_versiones(archivo)
        finally:
            if nueva:
                archivo.seek(0)  # la subida aún debe poder guardarse tal cual si algo falla
            else:
                archivo.close()  # sin esto el original queda bloqueado (en Windows no se puede borrar)
    except (ValueError, FileNotFoundError, OSError):
        # Archivo inexistente o corrupto en datos antiguos: no se bloquea el guardado
        logger.warning('No se pudo procesar la imagen', extra={'modelo': type(instancia).__name__,
                                                               'pk': instancia.pk})
        return False

    nombre_original = archivo.name
    if nueva or forzar:
        archivo.save(_nombre(nombre_original, ext), ContentFile(normal), save=False)
        if forzar and not nueva and borrar_original and archivo.name != nombre_original:
            archivo.storage.delete(nombre_original)
    if mini:
        mini.storage.delete(mini.name)  # la miniatura anterior ya no corresponde
    getattr(instancia, campo_mini).save(_nombre(nombre_original, ext_mini, '_mini'), ContentFile(pequena), save=False)
    return True


class ImagenOptimizadaMixin:
    """Para modelos con `imagen` + `imagen_miniatura`: procesa la imagen al guardar."""

    def save(self, *args, **kwargs):
        update_fields = kwargs.get('update_fields')
        # Un guardado parcial que no toca la imagen (p. ej. el recálculo de rating_avg) no la procesa:
        # la miniatura generada no se guardaría y se repetiría en cada valoración.
        if update_fields is None or 'imagen' in update_fields:
            if procesar_imagen(self) and update_fields is not None:
                kwargs['update_fields'] = set(update_fields) | {'imagen_miniatura'}
        super().save(*args, **kwargs)
