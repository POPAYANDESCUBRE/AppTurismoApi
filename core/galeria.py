"""
Galerías de fotos de lugares, restaurantes, alojamientos y eventos (varias fotos además de la portada).

- `FotoGaleria`: base de los modelos de foto. Cada foto subida se procesa como la portada
  (`ImagenOptimizadaMixin`): orientación corregida, **sin metadatos** (EXIF/GPS), máximo 1600 px y una
  miniatura de 640 px para las casillas del mosaico de la app. Se guarda en el almacenamiento por defecto
  (Cloudflare R2 en producción, disco en local).
- Al borrar una foto (o la entidad, por CASCADE) se borran sus archivos, cuando la transacción se confirma.
- `FotoGaleriaSerializer`: `{id, url, miniatura, orden}` con URLs absolutas. `url` es la del archivo
  o, en las fotos antiguas de lugares, el enlace guardado a mano.
- `GaleriaAdminMixin`: en el admin de la entidad, un campo para **subir varias fotos a la vez**; las
  existentes se ordenan o borran en la lista de debajo (inline).

La app enseña la portada y las fotos de la galería en un mosaico (1, 2, 3, 4 o "+N", como Facebook).
"""
from django import forms
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from rest_framework import serializers

from core.imagenes import ImagenOptimizadaMixin

MAX_FOTOS_POR_SUBIDA = 20


class FotoGaleria(ImagenOptimizadaMixin, models.Model):
    """Base abstracta: cada subclase declara la FK a su entidad (`related_name='imagenes'`), `imagen`
    e `imagen_miniatura` (con su `upload_to`)."""
    orden = models.PositiveIntegerField(default=0, help_text='Las fotos se muestran de menor a mayor.')
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ['orden', 'id']

    def url_archivo(self):
        return self.imagen.url if self.imagen else None

    def url_miniatura(self):
        return self.imagen_miniatura.url if self.imagen_miniatura else None


def _borrar(storage, nombre):
    if nombre:
        storage.delete(nombre)


@receiver(post_delete)
def borrar_archivos_de_foto(sender, instance, **kwargs):
    """Sin esto, borrar una foto (o su lugar, restaurante…) dejaría el archivo en R2 para siempre."""
    if not isinstance(instance, FotoGaleria):
        return
    for campo in (instance.imagen, instance.imagen_miniatura):
        if campo:
            storage, nombre = campo.storage, campo.name
            transaction.on_commit(lambda s=storage, n=nombre: _borrar(s, n))


def _absoluta(request, url):
    if not url:
        return None
    # build_absolute_uri deja igual una URL que ya es absoluta (R2 o enlaces antiguos)
    return request.build_absolute_uri(url) if request is not None else url


class FotoGaleriaSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    url = serializers.SerializerMethodField()
    miniatura = serializers.SerializerMethodField()
    orden = serializers.IntegerField(read_only=True)

    def get_url(self, obj) -> str | None:
        return _absoluta(self.context.get('request'), obj.url_archivo())

    def get_miniatura(self, obj) -> str | None:
        # Sin miniatura (foto antigua o sin procesar), la app usa la imagen completa
        return _absoluta(self.context.get('request'), obj.url_miniatura())


class EntradaVariosArchivos(forms.ClearableFileInput):
    allow_multiple_selected = True


class CampoVariasImagenes(forms.ImageField):
    """Acepta varios archivos y valida cada uno como imagen (Pillow)."""
    widget = EntradaVariosArchivos

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('required', False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        archivos = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        archivos = [a for a in archivos if a]
        if len(archivos) > MAX_FOTOS_POR_SUBIDA:
            raise forms.ValidationError(f'Como máximo {MAX_FOTOS_POR_SUBIDA} fotos por subida.')
        return [super(CampoVariasImagenes, self).clean(a, initial) for a in archivos]


def anadir_fotos(entidad, archivos):
    """Crea una foto de galería por archivo, al final del orden actual. Devuelve las fotos creadas."""
    relacion = entidad.imagenes
    modelo = relacion.model
    campo_fk = relacion.field.name
    siguiente = (relacion.aggregate(m=models.Max('orden'))['m'] or 0) + 1
    creadas = []
    for i, archivo in enumerate(archivos):
        foto = modelo(**{campo_fk: entidad}, orden=siguiente + i)
        foto.imagen = archivo
        foto.save()
        creadas.append(foto)
    return creadas


class FormularioConGaleria(forms.ModelForm):
    """Formulario base del admin de la entidad: el campo declarado aquí lo acepta modelform_factory."""
    fotos_nuevas = CampoVariasImagenes(
        label='Añadir fotos a la galería',
        help_text=(f'Puedes elegir varias a la vez (hasta {MAX_FOTOS_POR_SUBIDA}). Se añaden al final; '
                   'el orden y el borrado se cambian en la lista de fotos de abajo.'),
    )


class GaleriaAdminMixin:
    """Para el ModelAdmin de la entidad: añade el campo "Añadir fotos" (selección múltiple)."""
    form = FormularioConGaleria

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        archivos = form.cleaned_data.get('fotos_nuevas') or []
        if archivos:
            anadir_fotos(form.instance, archivos)


def inline_galeria(modelo_foto, campos=('imagen', 'vista_previa', 'orden')):
    """Inline del admin con la miniatura de cada foto, para ordenarlas o borrarlas."""
    from django.contrib import admin
    from django.utils.html import format_html

    class FotoInline(admin.TabularInline):
        model = modelo_foto
        extra = 0
        fields = campos
        readonly_fields = ('vista_previa',)
        ordering = ('orden', 'id')

        @admin.display(description='Vista previa')
        def vista_previa(self, obj):
            url = (obj.url_miniatura() or obj.url_archivo()) if obj and obj.pk else None
            return format_html('<img src="{}" style="height:64px;border-radius:6px">', url) if url else '—'

    return FotoInline
