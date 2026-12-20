"""Tests de scripts/copias/copias.py con un R2 falso en memoria (sin red ni Docker).

    python -m unittest discover -s scripts/copias
"""
import datetime as dt
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
import copias  # noqa: E402

AHORA = dt.datetime(2027, 3, 10, 8, 30, tzinfo=dt.timezone.utc)


class R2Falso:
    """Lo justo de la API de S3 que usa copias.py."""

    def __init__(self):
        self.buckets = {}  # bucket -> {clave: (bytes, fecha)}
        self.reloj = AHORA

    def poner(self, bucket, clave, datos, fecha=None):
        self.buckets.setdefault(bucket, {})[clave] = (datos, fecha or self.reloj)

    def get_paginator(self, _nombre):
        falso = self

        class Paginador:
            def paginate(self, Bucket, Prefix=''):
                objetos = falso.buckets.get(Bucket, {})
                claves = sorted(k for k in objetos if k.startswith(Prefix))
                for i in range(0, len(claves), 2):  # páginas de 2 para probar la paginación
                    yield {'Contents': [{'Key': k, 'ETag': '"%s"' % hashlib.md5(objetos[k][0]).hexdigest(),
                                         'LastModified': objetos[k][1]} for k in claves[i:i + 2]]}
                if not claves:
                    yield {}
        return Paginador()

    def upload_file(self, archivo, bucket, clave):
        with open(archivo, 'rb') as f:
            self.poner(bucket, clave, f.read())

    def download_file(self, bucket, clave, destino):
        with open(destino, 'wb') as f:
            f.write(self.buckets[bucket][clave][0])

    def copy_object(self, Bucket, Key, CopySource):
        self.poner(Bucket, Key, self.buckets[CopySource['Bucket']][CopySource['Key']][0])

    def put_object(self, Bucket, Key, Body):
        self.poner(Bucket, Key, Body)

    def delete_object(self, Bucket, Key):
        self.buckets.get(Bucket, {}).pop(Key, None)


ENV = {'R2_BUCKET': 'media', 'R2_BACKUP_BUCKET': 'copias', 'RETENCION_DIAS': '7',
       'DATABASE_URL': 'postgres://u:secreta@db.example:5432/x'}


class PodaBdTests(unittest.TestCase):
    def test_borra_las_de_mas_de_la_retencion_y_nunca_la_ultima(self):
        s3 = R2Falso()
        for dias in (1, 6, 8, 30):
            s3.poner('copias', f'bd/popayan-{dias:02d}.dump', b'x', AHORA - dt.timedelta(days=dias))
        borradas = copias.podar_bd(s3, 'copias', 7, AHORA)
        self.assertEqual(sorted(borradas), ['bd/popayan-08.dump', 'bd/popayan-30.dump'])
        self.assertEqual(sorted(s3.buckets['copias']), ['bd/popayan-01.dump', 'bd/popayan-06.dump'])

    def test_si_solo_quedan_copias_viejas_conserva_la_mas_reciente(self):
        s3 = R2Falso()
        s3.poner('copias', 'bd/a.dump', b'x', AHORA - dt.timedelta(days=40))
        s3.poner('copias', 'bd/b.dump', b'x', AHORA - dt.timedelta(days=20))
        copias.podar_bd(s3, 'copias', 7, AHORA)
        self.assertEqual(list(s3.buckets['copias']), ['bd/b.dump'])


class ImagenesTests(unittest.TestCase):
    def setUp(self):
        self.s3 = R2Falso()
        for n in ('media/a.jpg', 'media/b.jpg', 'media/c.jpg'):
            self.s3.poner('media', n, n.encode())

    def test_copia_las_nuevas_y_las_cambiadas_y_no_repite_las_iguales(self):
        r = copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA)
        self.assertEqual(r['copiadas'], 3)
        self.s3.poner('media', 'media/b.jpg', b'otra version')
        r = copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA)
        self.assertEqual((r['copiadas'], r['iguales']), (1, 2))
        self.assertEqual(self.s3.buckets['copias']['imagenes/media/b.jpg'][0], b'otra version')

    def test_una_borrada_se_conserva_la_retencion_y_despues_se_borra(self):
        copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA)
        self.s3.delete_object('media', 'media/a.jpg')  # p. ej. foto de una cuenta eliminada

        r = copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA)
        self.assertEqual(r['marcadas'], 1)
        self.assertIn('imagenes/media/a.jpg', self.s3.buckets['copias'])  # se puede deshacer

        self.s3.reloj = AHORA + dt.timedelta(days=3)
        r = copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA + dt.timedelta(days=3))
        self.assertEqual(r['borradas'], 0)

        r = copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA + dt.timedelta(days=8))
        self.assertEqual(r['borradas'], 1)
        self.assertNotIn('imagenes/media/a.jpg', self.s3.buckets['copias'])
        self.assertNotIn('borrados/media/a.jpg', self.s3.buckets['copias'])

    def test_si_vuelve_a_aparecer_se_quita_la_marca(self):
        copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA)
        self.s3.delete_object('media', 'media/a.jpg')
        copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA)
        self.s3.poner('media', 'media/a.jpg', b'media/a.jpg')
        r = copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA + dt.timedelta(days=30))
        self.assertEqual((r['recuperadas'], r['borradas']), (1, 0))
        self.assertNotIn('borrados/media/a.jpg', self.s3.buckets['copias'])

    def test_restaurar_devuelve_solo_las_que_faltan_y_con_vista_previa(self):
        copias.copiar_imagenes(self.s3, 'media', 'copias', 7, AHORA)
        self.s3.delete_object('media', 'media/a.jpg')
        self.s3.poner('media', 'media/b.jpg', b'mas nueva')
        self.assertEqual(copias.restaurar_imagenes(self.s3, 'copias', 'media', aplicar=False), ['imagenes/media/a.jpg'])
        self.assertNotIn('media/a.jpg', self.s3.buckets['media'])
        copias.restaurar_imagenes(self.s3, 'copias', 'media', aplicar=True)
        self.assertEqual(self.s3.buckets['media']['media/a.jpg'][0], b'media/a.jpg')
        self.assertEqual(self.s3.buckets['media']['media/b.jpg'][0], b'mas nueva')  # no sobrescribe


@mock.patch.dict(os.environ, ENV)
class OrdenCopiaTests(unittest.TestCase):
    def _args(self, **kw):
        return mock.Mock(pg_version='17', pg_local=False, sin_imagenes=False, **kw)

    def test_copia_completa_sube_la_bd_comprobada_poda_y_copia_imagenes(self):
        s3 = R2Falso()
        s3.poner('media', 'media/a.jpg', b'a')
        s3.poner('copias', 'bd/vieja.dump', b'x', AHORA - dt.timedelta(days=9))
        ordenes = []

        def ejecutar(orden, nombre):
            ordenes.append(orden)
            if nombre == 'pg_dump':
                with open(os.path.join(tempfile.gettempdir(), orden[-1].split('/copias/')[1].split()[0]), 'wb') as f:
                    f.write(b'PGDMP...')
                return ''
            return '215; 0 16400 TABLE DATA public usuarios postgres\n216; 0 16410 TABLE DATA public lugares x\n'

        with mock.patch.object(copias, '_ejecutar', side_effect=ejecutar), mock.patch('builtins.print') as salida:
            copias.copia(self._args(), s3=s3, ahora=AHORA)
        self.assertEqual(s3.buckets['copias']['bd/popayan-20270310-083000.dump'][0], b'PGDMP...')
        self.assertNotIn('bd/vieja.dump', s3.buckets['copias'])
        self.assertIn('imagenes/media/a.jpg', s3.buckets['copias'])
        # La URL (con la contraseña) nunca va en los argumentos ni en la salida
        self.assertFalse(any('secreta' in parte for orden in ordenes for parte in orden))
        self.assertNotIn('secreta', ' '.join(str(c) for c in salida.call_args_list))
        self.assertIn('postgres:17', ordenes[0])
        # Ningún archivo temporal se queda en el disco
        self.assertFalse([n for n in os.listdir(tempfile.gettempdir()) if n.endswith('.dump') and 'tmp' in n
                          and os.path.getmtime(os.path.join(tempfile.gettempdir(), n)) > AHORA.timestamp()])

    def test_copia_vacia_no_se_sube(self):
        s3 = R2Falso()
        with mock.patch.object(copias, '_ejecutar', return_value='; Archive created\n'):
            with self.assertRaises(copias.ErrorCopia):
                copias.copia(self._args(), s3=s3, ahora=AHORA)
        self.assertNotIn('copias', s3.buckets)

    def test_descargar_la_ultima(self):
        s3 = R2Falso()
        s3.poner('copias', 'bd/popayan-1.dump', b'vieja', AHORA - dt.timedelta(days=2))
        s3.poner('copias', 'bd/popayan-2.dump', b'nueva', AHORA - dt.timedelta(days=1))
        destino = os.path.join(tempfile.mkdtemp(), 'ultima.dump')
        with mock.patch('builtins.print'):
            copias.descargar(mock.Mock(nombre=None, destino=destino), s3=s3)
        with open(destino, 'rb') as f:
            self.assertEqual(f.read(), b'nueva')

    def test_falta_una_variable_da_error_claro(self):
        with mock.patch.dict(os.environ, {'R2_BACKUP_BUCKET': ''}), mock.patch('sys.stderr'):
            self.assertEqual(copias.main(['listar']), 1)


if __name__ == '__main__':
    unittest.main()
