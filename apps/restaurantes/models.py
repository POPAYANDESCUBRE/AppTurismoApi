from django.db import models
from core.imagenes import ImagenOptimizadaMixin
from core.galeria import FotoGaleria
from django.contrib.contenttypes.fields import GenericRelation
from apps.usuarios.models import InformacionBase


class CategoriaMenu(InformacionBase):
    nombre = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.nombre

    class Meta:
        db_table = "restaurantes.CategoriaMenu"
        verbose_name = "Categoria Menu"
        verbose_name_plural = "Categorias Menu"


class TipoRestaurante(InformacionBase):
    nombre = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.nombre

    class Meta:
        db_table = "restaurantes.TipoRestaurante"
        verbose_name = "Tipo de Restaurante"
        verbose_name_plural = "Tipos de Restaurantes"
        ordering = ['nombre']


class Restaurante(ImagenOptimizadaMixin, InformacionBase):
    nombre = models.CharField(max_length=100, unique=True)
    tipo_restaurante = models.ForeignKey(
        TipoRestaurante,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='restaurantes'
    )
    descripcion = models.TextField(blank=True, default='')
    direccion = models.CharField(max_length=200)
    latitud = models.FloatField()
    longitud = models.FloatField()
    imagen = models.ImageField(upload_to='media/imagenes/restaurantes', null=True, blank=True)
    # Generada al guardar (core/imagenes.py): la usan las listas y tarjetas de la app
    imagen_miniatura = models.ImageField(upload_to='media/imagenes/restaurantes/miniaturas', null=True, blank=True, editable=False)
    hora_apertura = models.TimeField(null=True, blank=True)
    hora_cierre = models.TimeField(null=True, blank=True)
    telefono = models.CharField(max_length=20, blank=True, default='')
    sitio_web = models.URLField(blank=True, default='')
    rating_avg = models.FloatField(default=0)
    rating_count = models.PositiveIntegerField(default=0)
    es_destacado = models.BooleanField(default=False)

    # Relaciones genéricas (Inversas)
    redes_sociales = GenericRelation('gestiones.EnlaceRedSocial')
    valoraciones = GenericRelation('gestiones.ValoracionComentario')

    def __str__(self):
        return self.nombre

    class Meta:
        db_table = "restaurantes.Restaurante"
        verbose_name = "Restaurante"
        verbose_name_plural = "Restaurantes"
        indexes = [
            models.Index(fields=['latitud', 'longitud']),
            models.Index(fields=['nombre']),
            # Home/Explorar: filter(estado=True, es_destacado=True).order_by('-rating_avg')
            models.Index(fields=['estado', 'es_destacado', '-rating_avg'], name='rest_destacado_rating_idx'),
        ]


class Plato(ImagenOptimizadaMixin, InformacionBase):
    restaurante = models.ForeignKey(Restaurante, on_delete=models.CASCADE, related_name='platos')
    categoria = models.ForeignKey(CategoriaMenu, on_delete=models.SET_NULL, null=True, blank=True, related_name='platos')
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True, default='')
    precio = models.DecimalField(max_digits=8, decimal_places=2)
    disponible = models.BooleanField(default=True)
    imagen = models.ImageField(upload_to='media/imagenes/platos', null=True, blank=True)
    # Generada al guardar (core/imagenes.py): la usan las listas y tarjetas de la app
    imagen_miniatura = models.ImageField(upload_to='media/imagenes/platos/miniaturas', null=True, blank=True, editable=False)

    def __str__(self):
        return f"{self.restaurante.nombre} — {self.nombre}"

    class Meta:
        db_table = "restaurantes.Plato"
        verbose_name = "Plato"
        verbose_name_plural = "Platos"
        unique_together = ('restaurante', 'nombre')


class ImagenRestaurante(FotoGaleria):
    """Foto de la galería (además de la portada `imagen`); ver core/galeria.py."""
    restaurante = models.ForeignKey(Restaurante, on_delete=models.CASCADE, related_name='imagenes')
    imagen = models.ImageField(upload_to='media/imagenes/restaurantes/galeria')
    imagen_miniatura = models.ImageField(upload_to='media/imagenes/restaurantes/galeria/miniaturas',
                                         null=True, blank=True, editable=False)

    def __str__(self):
        return f"{self.restaurante.nombre} — imagen {self.orden}"

    class Meta(FotoGaleria.Meta):
        db_table = "restaurantes.ImagenRestaurante"
        verbose_name = "Imagen Restaurante"
        verbose_name_plural = "Imágenes Restaurante"
