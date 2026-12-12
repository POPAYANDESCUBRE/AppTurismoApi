"""Correos sin distinguir mayúsculas: normaliza los existentes y añade la restricción única.

Si hay cuentas que solo difieren en mayúsculas (Ana@x.com y ana@x.com), la migración se detiene
SIN tocar nada: fusionarlas o borrar una es una decisión humana (favoritos, reseñas e historial
están ligados a cada cuenta). Se informa de los ids, nunca de los correos (los logs de Railway
no deben contener datos personales).
"""
from collections import defaultdict

from django.db import migrations, models
from django.db.models.functions import Lower


def normalizar_correos(apps, schema_editor):
    Usuario = apps.get_model('usuarios', 'Usuario')
    grupos = defaultdict(list)
    for pk, correo in Usuario.objects.values_list('pk', 'correo'):
        grupos[(correo or '').strip().lower()].append(pk)

    duplicados = [sorted(ids) for ids in grupos.values() if len(ids) > 1]
    if duplicados:
        raise RuntimeError(
            'Hay cuentas cuyo correo solo difiere en mayúsculas (ids de usuario: '
            f'{duplicados}). Decide cuál conservar en cada grupo, fusiona o borra las demás y '
            'vuelve a ejecutar migrate.'
        )

    for correo, (pk,) in grupos.items():
        Usuario.objects.filter(pk=pk).exclude(correo=correo).update(correo=correo)


class Migration(migrations.Migration):

    dependencies = [
        ('usuarios', '0004_politica_aceptada'),
    ]

    operations = [
        migrations.RunPython(normalizar_correos, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='usuario',
            constraint=models.UniqueConstraint(Lower('correo'), name='usuario_correo_unico_sin_mayusculas'),
        ),
    ]
