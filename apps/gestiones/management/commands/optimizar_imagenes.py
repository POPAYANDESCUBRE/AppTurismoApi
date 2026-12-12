"""
Optimiza las imágenes que ya existen: genera las miniaturas que falten y, con --originales, también
reduce los originales (máx. 1600 px, sin metadatos EXIF) y borra los archivos antiguos.

    python manage.py optimizar_imagenes               # solo miniaturas que falten
    python manage.py optimizar_imagenes --originales  # además, reduce los originales
    python manage.py optimizar_imagenes --simular     # muestra qué haría, sin cambiar nada

Las imágenes nuevas ya se procesan al guardarlas (core/imagenes.py).
"""
from django.core.management.base import BaseCommand

from apps.alojamientos.models import Alojamiento
from apps.eventos.models import Evento
from apps.lugaresturisticos.models import LugarTuristico
from apps.restaurantes.models import Plato, Restaurante
from core.imagenes import procesar_imagen

MODELOS = (LugarTuristico, Restaurante, Plato, Alojamiento, Evento)


class Command(BaseCommand):
    help = 'Genera miniaturas y, opcionalmente, reduce las imágenes originales ya subidas.'

    def add_arguments(self, parser):
        parser.add_argument('--originales', action='store_true',
                            help='Reduce también los originales y borra los archivos antiguos.')
        parser.add_argument('--simular', action='store_true', help='No cambia nada; solo cuenta.')

    def handle(self, *args, originales=False, simular=False, **options):
        total = 0
        for modelo in MODELOS:
            # objects_all: incluye los retirados (estado=False), que pueden volver a publicarse
            qs = modelo.objects_all.exclude(imagen='').exclude(imagen__isnull=True)
            if not originales:
                qs = qs.filter(imagen_miniatura__in=['', None])
            hechos = 0
            for obj in qs.iterator():
                if simular:
                    hechos += 1
                    continue
                if procesar_imagen(obj, forzar=originales, borrar_original=originales):
                    # Ya procesada y con miniatura: el save() del mixin no vuelve a hacer nada
                    obj.save(update_fields=['imagen', 'imagen_miniatura'])
                    hechos += 1
            total += hechos
            self.stdout.write(f'{modelo.__name__}: {hechos}')
        accion = 'se procesarían' if simular else 'procesadas'
        self.stdout.write(self.style.SUCCESS(f'{total} imágenes {accion}.'))
