"""
Paso 6 del plan de recuperación (docs/PLAN_RECUPERACION.md, 4.1): tras restaurar una copia, vuelve a borrar
las cuentas que se eliminaron entre la copia y el desastre. La copia las resucita y la app promete borrado real.

Lee los eventos `cuenta_eliminada` (logger `seguridad`) de los logs y borra cada cuenta igual que
`DELETE /me/` (apps/usuarios/borrado.py), nunca como el admin.

    python manage.py reaplicar_borrados --desde 2026-12-19T18:13:07Z --log logs.json [--aplicar]
    railway logs --json | python manage.py reaplicar_borrados --desde ... --log - --aplicar

Sin --aplicar solo muestra lo que haría. Se puede repetir sin riesgo: lo que ya está borrado se salta.

--desde es la hora de la copia restaurada. Solo cuentan los eventos posteriores y solo se borran cuentas
creadas antes o en ese momento: tras restaurar, las secuencias vuelven a las de la copia y un usuario nuevo
puede recibir el id de una cuenta borrada en el log. A ese no se le toca.

Formatos de log aceptados, una línea por evento: el JSON de core/logging_estructurado.py, ese mismo JSON
como texto en el campo `message` (export de Railway) o precedido de texto (prefijo de fecha). Las demás
líneas se ignoran. Con --ids se añaden ids a mano (p. ej. si el log se exportó en otro formato).
En la salida solo aparecen ids, nunca correos.
"""
import json
import logging
import sys
from datetime import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.usuarios.borrado import borrar_cuenta
from apps.usuarios.models import Usuario
from core.logging_estructurado import evento_seguridad

EVENTO = 'cuenta_eliminada'


def parsear_fecha(texto):
    """ISO 8601 ('Z' admitida). Sin zona horaria se entiende la de settings.TIME_ZONE."""
    try:
        valor = datetime.fromisoformat(texto.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    if timezone.is_naive(valor):
        valor = timezone.make_aware(valor)
    return valor


def evento_de_linea(linea):
    """Devuelve el dict del evento de seguridad de una línea de log, o None si no lo es."""
    inicio = linea.find('{')
    if inicio < 0 or EVENTO not in linea:
        return None
    try:
        datos = json.loads(linea[inicio:])
    except ValueError:
        return None
    if not isinstance(datos, dict):
        return None
    # Export de Railway: nuestra línea JSON va como texto en `message`
    if datos.get('evento') is None and isinstance(datos.get('message'), str):
        return evento_de_linea(datos['message'])
    return datos if datos.get('evento') == EVENTO else None


def ids_borrados_desde(lineas, desde):
    """Ids de `cuenta_eliminada` con fecha posterior a `desde`, y cuántas líneas del evento no se entendieron."""
    ids, ilegibles = set(), 0
    for linea in lineas:
        if EVENTO not in linea:
            continue
        evento = evento_de_linea(linea)
        fecha = parsear_fecha(str(evento.get('ts', ''))) if evento else None
        try:
            usuario_id = int(evento['usuario_id']) if evento else None
        except (KeyError, TypeError, ValueError):
            usuario_id = None
        if fecha is None or usuario_id is None:
            ilegibles += 1
        elif fecha > desde:
            ids.add(usuario_id)
    return ids, ilegibles


class Command(BaseCommand):
    help = 'Tras restaurar una copia, vuelve a borrar las cuentas eliminadas después de ella (según los logs).'

    def add_arguments(self, parser):
        parser.add_argument('--desde', required=True,
                            help='Hora de la copia restaurada (ISO 8601, p. ej. 2026-12-19T18:13:07Z).')
        parser.add_argument('--log', nargs='+', default=[], metavar='ARCHIVO',
                            help="Archivos de log; '-' lee de la entrada estándar.")
        parser.add_argument('--ids', type=int, nargs='+', default=[], help='Ids de cuentas añadidos a mano.')
        parser.add_argument('--aplicar', action='store_true', help='Borra de verdad (sin esto solo muestra).')

    def handle(self, *args, **opciones):
        desde = parsear_fecha(opciones['desde'])
        if desde is None:
            raise CommandError(f"--desde no es una fecha ISO 8601: {opciones['desde']!r}")
        if not opciones['log'] and not opciones['ids']:
            raise CommandError('Indica al menos un --log o --ids.')

        ids, ilegibles = set(opciones['ids']), 0
        for ruta in opciones['log']:
            try:
                if ruta == '-':
                    encontrados, malas = ids_borrados_desde(sys.stdin, desde)
                else:
                    with open(ruta, encoding='utf-8', errors='replace') as archivo:
                        encontrados, malas = ids_borrados_desde(archivo, desde)
            except OSError as error:
                raise CommandError(f'No se puede leer {ruta}: {error.strerror}')
            ids |= encontrados
            ilegibles += malas

        aplicar = opciones['aplicar']
        self.stdout.write(f'Copia del {desde.isoformat()}. Cuentas borradas después según los logs: {sorted(ids) or "ninguna"}')
        if ilegibles:
            self.stdout.write(self.style.WARNING(
                f'{ilegibles} línea(s) con "{EVENTO}" sin fecha o id legibles: revisarlas a mano (y usar --ids).'))

        resumen = {'borradas': 0, 'ya_borradas': 0, 'posteriores': 0}
        for usuario_id in sorted(ids):
            usuario = Usuario.objects.filter(pk=usuario_id).first()
            if usuario is None:
                resumen['ya_borradas'] += 1
                self.stdout.write(f'  {usuario_id}: no está en la BD (nada que hacer)')
            elif usuario.fecha_creacion > desde:
                resumen['posteriores'] += 1
                self.stdout.write(self.style.WARNING(
                    f'  {usuario_id}: SE CONSERVA, la cuenta actual se creó después de la copia (otro usuario con el mismo id)'))
            elif aplicar:
                resenas = borrar_cuenta(usuario)
                evento_seguridad('cuenta_borrada_tras_restaurar', nivel=logging.INFO, usuario_id=usuario_id)
                resumen['borradas'] += 1
                self.stdout.write(self.style.SUCCESS(f'  {usuario_id}: borrada ({resenas} reseña(s))'))
            else:
                resumen['borradas'] += 1
                self.stdout.write(f'  {usuario_id}: se borraría')

        verbo = 'Borradas' if aplicar else 'Se borrarían'
        self.stdout.write(f"{verbo}: {resumen['borradas']} · ya no estaban: {resumen['ya_borradas']} · "
                          f"conservadas (creadas después de la copia): {resumen['posteriores']}")
        if not aplicar and resumen['borradas']:
            self.stdout.write('Vista previa: repetir con --aplicar para borrar.')
