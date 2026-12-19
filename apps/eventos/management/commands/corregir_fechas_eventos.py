"""
Corrige las fechas de eventos escritas en el admin cuando TIME_ZONE era 'UTC'.

Con 'UTC', quien escribía "19/12 08:00" pensando en la hora de Popayán guardaba 08:00 UTC (las 3:00 en
Colombia). Este comando reinterpreta esa hora como hora de Popayán: 08:00 UTC → 08:00 -05:00 (13:00 UTC).

Sin --aplicar solo muestra los cambios. Ejecutarlo UNA sola vez por evento: cada ejecución con
--aplicar vuelve a sumar las 5 horas. Con --ids se limita a esos eventos.
"""
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.eventos.models import Evento

POPAYAN = ZoneInfo('America/Bogota')
CAMPOS = ('fecha_inicio', 'fecha_fin')


def como_hora_local(valor):
    """La hora "de reloj" guardada como UTC pasa a ser esa misma hora en Popayán."""
    return valor.astimezone(dt_timezone.utc).replace(tzinfo=POPAYAN)


class Command(BaseCommand):
    help = 'Reinterpreta como hora de Popayán las fechas de eventos escritas cuando TIME_ZONE era UTC.'

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true', help='Guarda los cambios (sin esto solo los muestra).')
        parser.add_argument('--ids', type=int, nargs='+', help='Solo estos eventos.')

    def handle(self, *args, **opciones):
        eventos = Evento.objects.order_by('id')
        if opciones['ids']:
            eventos = eventos.filter(id__in=opciones['ids'])

        aplicar = opciones['aplicar']
        with transaction.atomic():
            for evento in eventos:
                cambios = {campo: como_hora_local(getattr(evento, campo)) for campo in CAMPOS}
                for campo, nuevo in cambios.items():
                    antes = getattr(evento, campo).astimezone(POPAYAN)
                    # Texto ASCII: la consola de Windows (cp1252) no imprime flechas
                    self.stdout.write(f'{evento.id} {evento.nombre} - {campo}: {antes:%Y-%m-%d %H:%M} -> '
                                      f'{nuevo.astimezone(POPAYAN):%Y-%m-%d %H:%M} (hora de Popayán)')
                if aplicar:
                    # update() en vez de save(): no reprocesa la imagen ni toca otros campos
                    Evento.objects.filter(pk=evento.pk).update(**cambios)

        if aplicar:
            self.stdout.write(self.style.SUCCESS('Fechas corregidas. No volver a ejecutarlo con estos eventos.'))
        else:
            self.stdout.write(self.style.WARNING('Solo vista previa: añade --aplicar para guardar.'))
