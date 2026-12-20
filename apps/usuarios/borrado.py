"""
Borrado real de una cuenta, compartido por `DELETE /me/` y el comando `reaplicar_borrados`.

Ley 1581 de 2012 y política de Google Play: favoritos, historial, notificaciones y preferencias caen en
CASCADE; las reseñas son SET_NULL, así que se borran aquí explícitamente (una a una, para que la señal
recalcule rating_avg/rating_count de cada lugar). La foto de perfil se borra del almacenamiento (R2)
cuando la transacción se confirma. El correo queda libre. Borrar el usuario desde el admin
NO hace esto: dejaría sus reseñas sin usuario y las medias sin recalcular.
"""
from django.db import transaction

from apps.gestiones.models import ValoracionComentario
from apps.usuarios.avatar import borrar_archivo


def borrar_cuenta(usuario):
    """Borra la cuenta y sus datos en una transacción. Devuelve cuántas reseñas se borraron."""
    with transaction.atomic():
        resenas = 0
        for valoracion in ValoracionComentario.objects.filter(usuario=usuario):
            valoracion.delete()
            resenas += 1
        avatar_url = usuario.avatar_url
        usuario.delete()
        # Solo si el borrado se confirma: si la transacción falla, la cuenta sigue y conserva su foto
        transaction.on_commit(lambda: borrar_archivo(avatar_url))
    return resenas
