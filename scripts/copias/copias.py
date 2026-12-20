"""
Copias de seguridad de producción (checklist #34) y su restauración. Solo necesita `boto3`
(no carga Django): lo ejecuta el workflow `.github/workflows/copias.yml` una vez al día, fuera de Railway,
para que las copias sobrevivan aunque se pierda la cuenta o el proyecto de Railway.

    python scripts/copias/copias.py copia               # BD + imágenes + poda (lo que hace el workflow)
    python scripts/copias/copias.py listar              # copias de la BD disponibles
    python scripts/copias/copias.py descargar --ultima  # baja la última copia para pg_restore
    python scripts/copias/copias.py restaurar-imagenes  # vista previa; --aplicar para copiar

Dónde queda cada cosa, en un bucket de R2 distinto del de las imágenes (`R2_BACKUP_BUCKET`):
- `bd/popayan-AAAAMMDD-HHMMSS.dump`: `pg_dump --format=custom`, comprobado con `pg_restore --list`
  antes de subirlo. Se borran las de más de RETENCION_DIAS días (la política de privacidad lo promete:
  debe coincidir con LEGAL_RETENCION_BACKUPS_DIAS).
- `imagenes/<nombre>`: copia de cada imagen del bucket `R2_BUCKET`. Si una imagen desaparece del
  original (borrada por error o porque se eliminó la cuenta), la copia se conserva RETENCION_DIAS días
  (marca en `borrados/<nombre>`) y después se borra: así un borrado accidental se puede deshacer y
  una cuenta eliminada no se queda en las copias para siempre.

Variables: R2_ACCOUNT_ID, R2_BUCKET, R2_BACKUP_BUCKET, R2_BACKUP_ACCESS_KEY_ID, R2_BACKUP_SECRET_ACCESS_KEY
(token con lectura en R2_BUCKET y escritura en R2_BACKUP_BUCKET), RETENCION_DIAS (7 por defecto) y, para
`copia`, DATABASE_URL (la URL pública de PostgreSQL de Railway). Nunca se imprime ninguna de ellas.
"""
import argparse
import datetime as dt
import os
import subprocess
import sys
import tempfile

PREFIJO_BD = 'bd/'
PREFIJO_IMAGENES = 'imagenes/'
PREFIJO_BORRADOS = 'borrados/'
FORMATO_NOMBRE = 'popayan-%Y%m%d-%H%M%S.dump'


class ErrorCopia(Exception):
    pass


def _ahora():
    return dt.datetime.now(dt.timezone.utc)


def _env(nombre, defecto=None):
    valor = os.environ.get(nombre, '').strip()
    if not valor:
        if defecto is not None:
            return defecto
        raise ErrorCopia(f'Falta la variable {nombre}')
    return valor


def cliente_r2():
    import boto3
    from botocore.config import Config
    return boto3.client(
        's3',
        endpoint_url=f"https://{_env('R2_ACCOUNT_ID')}.r2.cloudflarestorage.com",
        aws_access_key_id=_env('R2_BACKUP_ACCESS_KEY_ID'),
        aws_secret_access_key=_env('R2_BACKUP_SECRET_ACCESS_KEY'),
        region_name='auto',
        config=Config(signature_version='s3v4', retries={'max_attempts': 5, 'mode': 'standard'}),
    )


def listar_objetos(s3, bucket, prefijo=''):
    """{nombre: {'etag', 'fecha'}} de todos los objetos (con paginación)."""
    objetos = {}
    for pagina in s3.get_paginator('list_objects_v2').paginate(Bucket=bucket, Prefix=prefijo):
        for o in pagina.get('Contents', []):
            objetos[o['Key']] = {'etag': o['ETag'].strip('"'), 'fecha': o['LastModified']}
    return objetos


# ---------------------------------------------------------------- base de datos

def orden_pg(version, local=False):
    """
    Prefijo para ejecutar pg_dump / pg_restore. En el workflow, la imagen oficial `postgres:<versión>`
    (pg_dump debe ser de la misma versión que el servidor o más nueva); en local, los programas instalados.
    La URL va en una variable de entorno, no en los argumentos (no aparece en la lista de procesos).
    """
    if local:
        return []
    usuario = ['--user', f'{os.getuid()}:{os.getgid()}'] if hasattr(os, 'getuid') else []  # el archivo es del runner
    return ['docker', 'run', '--rm', '-i', *usuario, '-e', 'DATABASE_URL',
            '-v', f'{tempfile.gettempdir()}:/copias', f'postgres:{version}']


def volcar_bd(destino, version, local=False):
    prefijo = orden_pg(version, local)
    if local:
        dump = ['pg_dump', '--format=custom', '--no-owner', '--no-acl', '--file', destino, os.environ['DATABASE_URL']]
        comprobar = ['pg_restore', '--list', destino]
    else:
        en_contenedor = '/copias/' + os.path.basename(destino)
        dump = prefijo + ['sh', '-c', f'pg_dump --format=custom --no-owner --no-acl --file {en_contenedor} "$DATABASE_URL"']
        comprobar = prefijo + ['pg_restore', '--list', en_contenedor]
    _ejecutar(dump, 'pg_dump')
    lista = _ejecutar(comprobar, 'pg_restore --list')
    tablas = sum(1 for linea in lista.splitlines() if ' TABLE DATA ' in linea)
    if tablas == 0:
        raise ErrorCopia('La copia no contiene datos de ninguna tabla: no se sube')
    return tablas


def _ejecutar(orden, nombre):
    r = subprocess.run(orden, capture_output=True, text=True, env=os.environ.copy())
    if r.returncode != 0:
        # stderr de pg_dump no incluye la contraseña; aun así, solo las últimas líneas
        raise ErrorCopia(f'{nombre} falló ({r.returncode}): ' + '\n'.join(r.stderr.strip().splitlines()[-3:]))
    return r.stdout


def subir_copia_bd(s3, bucket, archivo, ahora):
    nombre = PREFIJO_BD + ahora.strftime(FORMATO_NOMBRE)
    s3.upload_file(archivo, bucket, nombre)
    return nombre


def podar_bd(s3, bucket, retencion_dias, ahora):
    """Borra las copias de la BD con más de `retencion_dias`; nunca la más reciente."""
    copias = sorted(listar_objetos(s3, bucket, PREFIJO_BD).items(), key=lambda kv: kv[1]['fecha'])
    limite = ahora - dt.timedelta(days=retencion_dias)
    borradas = [k for k, v in copias[:-1] if v['fecha'] < limite]
    for k in borradas:
        s3.delete_object(Bucket=bucket, Key=k)
    return borradas


# ---------------------------------------------------------------- imágenes

def copiar_imagenes(s3, origen, destino, retencion_dias, ahora):
    fuente = listar_objetos(s3, origen)
    copia = listar_objetos(s3, destino, PREFIJO_IMAGENES)
    marcas = listar_objetos(s3, destino, PREFIJO_BORRADOS)
    res = {'copiadas': 0, 'iguales': 0, 'marcadas': 0, 'borradas': 0, 'recuperadas': 0}

    for nombre, info in fuente.items():
        clave = PREFIJO_IMAGENES + nombre
        if clave in copia and copia[clave]['etag'] == info['etag']:
            res['iguales'] += 1
        else:
            s3.copy_object(Bucket=destino, Key=clave, CopySource={'Bucket': origen, 'Key': nombre})
            res['copiadas'] += 1
        if PREFIJO_BORRADOS + nombre in marcas:  # volvió a aparecer en el original
            s3.delete_object(Bucket=destino, Key=PREFIJO_BORRADOS + nombre)
            res['recuperadas'] += 1

    limite = ahora - dt.timedelta(days=retencion_dias)
    for clave in copia:
        nombre = clave[len(PREFIJO_IMAGENES):]
        if nombre in fuente:
            continue
        marca = PREFIJO_BORRADOS + nombre
        if marca not in marcas:
            s3.put_object(Bucket=destino, Key=marca, Body=b'')
            res['marcadas'] += 1
        elif marcas[marca]['fecha'] < limite:
            s3.delete_object(Bucket=destino, Key=clave)
            s3.delete_object(Bucket=destino, Key=marca)
            res['borradas'] += 1
    return res


def restaurar_imagenes(s3, copia, destino, aplicar):
    """Devuelve al bucket de imágenes las que faltan (nunca sobrescribe)."""
    actuales = listar_objetos(s3, destino)
    faltan = [k for k in listar_objetos(s3, copia, PREFIJO_IMAGENES) if k[len(PREFIJO_IMAGENES):] not in actuales]
    if aplicar:
        for clave in faltan:
            s3.copy_object(Bucket=destino, Key=clave[len(PREFIJO_IMAGENES):], CopySource={'Bucket': copia, 'Key': clave})
    return faltan


# ---------------------------------------------------------------- órdenes

def copia(args, s3=None, ahora=None):
    s3 = s3 or cliente_r2()
    ahora = ahora or _ahora()
    retencion = int(_env('RETENCION_DIAS', '7'))
    respaldo = _env('R2_BACKUP_BUCKET')
    _env('DATABASE_URL')
    with tempfile.NamedTemporaryFile(suffix='.dump', delete=False, dir=tempfile.gettempdir()) as f:
        archivo = f.name
    try:
        tablas = volcar_bd(archivo, args.pg_version, local=args.pg_local)
        nombre = subir_copia_bd(s3, respaldo, archivo, ahora)
        print(f'BD: {nombre} ({os.path.getsize(archivo) // 1024} KB, {tablas} tablas con datos)')
    finally:
        os.remove(archivo)
    print(f'BD: borradas {len(podar_bd(s3, respaldo, retencion, ahora))} copias de más de {retencion} días')
    if args.sin_imagenes:
        return
    res = copiar_imagenes(s3, _env('R2_BUCKET'), respaldo, retencion, ahora)
    print('Imágenes: ' + ', '.join(f'{v} {k}' for k, v in res.items()))


def listar(args, s3=None):
    s3 = s3 or cliente_r2()
    copias = sorted(listar_objetos(s3, _env('R2_BACKUP_BUCKET'), PREFIJO_BD).items(), key=lambda kv: kv[1]['fecha'])
    for k, v in copias:
        print(f"{v['fecha']:%Y-%m-%d %H:%M} UTC  {k}")
    return [k for k, _ in copias]


def descargar(args, s3=None):
    s3 = s3 or cliente_r2()
    bucket = _env('R2_BACKUP_BUCKET')
    if args.nombre:
        nombre = args.nombre
    else:
        copias = sorted(listar_objetos(s3, bucket, PREFIJO_BD).items(), key=lambda kv: kv[1]['fecha'])
        if not copias:
            raise ErrorCopia('No hay ninguna copia de la BD')
        nombre = copias[-1][0]
    destino = args.destino or os.path.basename(nombre)
    s3.download_file(bucket, nombre, destino)
    print(f'{nombre} → {destino}\nRestaurar (ver docs/PLAN_RECUPERACION.md, 4.1):\n'
          f'  pg_restore --no-owner --no-acl --clean --if-exists --dbname "$NUEVA_DATABASE_URL" {destino}')
    return destino


def restaurar_imagenes_cmd(args, s3=None):
    s3 = s3 or cliente_r2()
    faltan = restaurar_imagenes(s3, _env('R2_BACKUP_BUCKET'), _env('R2_BUCKET'), args.aplicar)
    accion = 'Copiadas' if args.aplicar else 'Faltan (vista previa; --aplicar para copiarlas)'
    print(f'{accion}: {len(faltan)}')
    return faltan


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = p.add_subparsers(dest='orden', required=True)
    c = sub.add_parser('copia', help='copia de la BD y de las imágenes, y poda')
    c.add_argument('--pg-version', default=os.environ.get('PG_VERSION', '17'),
                   help='versión de la imagen postgres para pg_dump (la del servidor o más nueva)')
    c.add_argument('--pg-local', action='store_true', help='usar pg_dump instalado en vez de Docker')
    c.add_argument('--sin-imagenes', action='store_true')
    c.set_defaults(func=copia)
    sub.add_parser('listar').set_defaults(func=listar)
    d = sub.add_parser('descargar')
    grupo = d.add_mutually_exclusive_group(required=True)
    grupo.add_argument('--ultima', action='store_true')
    grupo.add_argument('--nombre')
    d.add_argument('--destino')
    d.set_defaults(func=descargar)
    r = sub.add_parser('restaurar-imagenes')
    r.add_argument('--aplicar', action='store_true')
    r.set_defaults(func=restaurar_imagenes_cmd)
    args = p.parse_args(argv)
    try:
        args.func(args)
    except ErrorCopia as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
