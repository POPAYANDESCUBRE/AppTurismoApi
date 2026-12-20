from django.contrib import admin
from apps.lugaresturisticos.models import LugarTuristico, TipoLugarTuristico, ImagenLugar, EtiquetaLugar
from core.galeria import GaleriaAdminMixin, inline_galeria

# Fotos de la galería; `url` solo para las antiguas (enlace escrito a mano)
ImagenLugarInline = inline_galeria(ImagenLugar, campos=('imagen', 'vista_previa', 'url', 'orden'))


class EtiquetaLugarInline(admin.TabularInline):
    model = EtiquetaLugar
    extra = 1


class LugarTuristicoAdmin(GaleriaAdminMixin, admin.ModelAdmin):
    list_display = ('nombre', 'rating_avg', 'rating_count', 'es_destacado', 'estado')
    list_filter = ('es_destacado', 'estado', 'tipo_lugar_turistico')
    inlines = [ImagenLugarInline, EtiquetaLugarInline]


# Register your models here.
admin.site.register(LugarTuristico, LugarTuristicoAdmin)
admin.site.register(TipoLugarTuristico)