from django.contrib import admin
from apps.alojamientos.models import Alojamiento, ImagenAlojamiento, TipoAlojamiento, TipoHabitacion
from core.galeria import GaleriaAdminMixin, inline_galeria


class AlojamientoAdmin(GaleriaAdminMixin, admin.ModelAdmin):
    list_display = ('nombre', 'rating_avg', 'rating_count', 'es_destacado', 'estado')
    inlines = [inline_galeria(ImagenAlojamiento)]


admin.site.register(TipoAlojamiento)
admin.site.register(TipoHabitacion)
admin.site.register(Alojamiento, AlojamientoAdmin)
