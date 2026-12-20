from django.contrib import admin
from apps.restaurantes.models import CategoriaMenu, ImagenRestaurante, Restaurante, Plato, TipoRestaurante
from core.galeria import GaleriaAdminMixin, inline_galeria


class RestauranteAdmin(GaleriaAdminMixin, admin.ModelAdmin):
    list_display = ('nombre', 'rating_avg', 'rating_count', 'es_destacado', 'estado')
    inlines = [inline_galeria(ImagenRestaurante)]


admin.site.register(TipoRestaurante)
admin.site.register(CategoriaMenu)
admin.site.register(Restaurante, RestauranteAdmin)
admin.site.register(Plato)
