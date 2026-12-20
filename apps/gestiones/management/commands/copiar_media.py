"""
Sube al almacenamiento configurado (Cloudflare R2 en producción, BE-P8) las imágenes a las que apunta la
base de datos y que hoy solo están en disco: las del repo (`media/`) o las de una copia local.

    python manage.py copiar_media                      # vista previa: qué subiría y qué falta
    python manage.py copiar_media --aplicar            # sube las que aún no están
    python manage.py copiar_media --origen /ruta --aplicar

Recorre todos los `ImageField`/`FileField` de todos los modelos. Mantiene el mismo nombre (la base de
datos no cambia) y no sobrescribe nada que ya esté en el destino, así que se puede repetir. Después,
`python manage.py optimizar_imagenes` genera las miniaturas que falten (BE-P9).

--origen es la carpeta desde la que se resuelven los nombres guardados (`media/imagenes/...`); por
defecto, la raíz del repo.
"""
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import models


def nombres_en_bd():
    """Nombres de archivo distintos guardados en cualquier FileField (incluidos los registros retirados)."""
    nombres = set()
    for modelo in apps.get_models():
        campos = [c.name for c in modelo._meta.get_fields() if isinstance(c, models.FileField)]
        if not campos:
            continue
        gestor = getattr(modelo, 'objects_all', modelo._base_manager)
        for campo in campos:
            valores = gestor.exclude(**{campo: ''}).exclude(**{f'{campo}__isnull': True}).values_list(campo, flat=True)
            nombres.update(valores)
    return sorted(nombres)


class Command(BaseCommand):
    help = 'Sube al almacenamiento configurado (R2) las imágenes de la base de datos que solo están en disco.'

    def add_arguments(self, parser):
        parser.add_argument('--origen', default=str(Path(settings.BASE_DIR).parent),
                            help='Carpeta desde la que se resuelven los nombres guardados (por defecto, la raíz del repo).')
        parser.add_argument('--aplicar', action='store_true', help='Sube de verdad (sin esto solo muestra).')

    def handle(self, *args, origen, aplicar, **opciones):
        origen = Path(origen)
        if not origen.is_dir():
            raise CommandError(f'--origen no es una carpeta: {origen}')
        destino = type(default_storage).__name__
        self.stdout.write(f'Destino: {destino}. Origen: {origen}')

        subidas, ya_estaban, faltan = 0, 0, []
        for nombre in nombres_en_bd():
            if default_storage.exists(nombre):
                ya_estaban += 1
                continue
            local = origen / nombre
            if not local.is_file():
                faltan.append(nombre)
                continue
            if aplicar:
                with local.open('rb') as archivo:
                    guardado = default_storage.save(nombre, File(archivo))
                if guardado != nombre:
                    # No debería pasar (no existía); si pasa, la BD apuntaría a otro nombre
                    self.stdout.write(self.style.ERROR(f'  {nombre}: se guardó como {guardado}; revisar a mano'))
                    continue
            subidas += 1

        verbo = 'Subidas' if aplicar else 'Se subirían'
        self.stdout.write(f'{verbo}: {subidas} · ya estaban: {ya_estaban} · sin archivo local: {len(faltan)}')
        for nombre in faltan:
            self.stdout.write(self.style.WARNING(f'  falta en disco: {nombre}'))
        if not aplicar and subidas:
            self.stdout.write('Vista previa: repetir con --aplicar para subir.')
