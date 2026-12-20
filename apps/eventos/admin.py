from django.contrib import admin
from apps.eventos.models import Evento, ImagenEvento, TipoEvento
from core.galeria import GaleriaAdminMixin, inline_galeria


class EventoAdmin(GaleriaAdminMixin, admin.ModelAdmin):
    list_display = ('nombre', 'fecha_inicio', 'es_destacado', 'estado')
    inlines = [inline_galeria(ImagenEvento)]


admin.site.register(TipoEvento)
admin.site.register(Evento, EventoAdmin)
