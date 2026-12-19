"""Crea o borra los usuarios de la prueba de carga (correo carga-N@loadtest.local).
Uso (desde la raíz, con PYTHONPATH=scripts/carga y DJANGO_SETTINGS_MODULE=loadtest_settings):
    python manage.py shell -c "exec(open('scripts/carga/usuarios.py').read()); crear(30)"   y al terminar   borrar()"""
from apps.usuarios.models import Usuario
from apps.gestiones.models import ValoracionComentario, Favorito

CLAVE = "CargaLocal-2026!"

def crear(n):
    for i in range(n):
        correo = f"carga-{i}@loadtest.local"
        if not Usuario.objects.filter(correo=correo).exists():
            Usuario.objects.create_user(correo=correo, password=CLAVE, nombre="Carga", apellido=str(i))
    print("usuarios de carga:", Usuario.objects.filter(correo__endswith="@loadtest.local").count())

def borrar():
    usuarios = Usuario.objects.filter(correo__endswith="@loadtest.local")
    # Una a una: la señal post_delete recalcula rating_avg/rating_count de cada entidad
    vals = list(ValoracionComentario.objects.filter(usuario__in=usuarios))
    for v in vals:
        v.delete()
    favs = Favorito.objects.filter(usuario__in=usuarios).count()
    n = usuarios.count()
    usuarios.delete()
    print(f"borrados: {len(vals)} valoraciones, {favs} favoritos, {n} usuarios")
