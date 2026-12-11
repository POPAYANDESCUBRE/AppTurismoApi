from django.urls import path

from .views import PaginaLegal

urlpatterns = [
    path('privacidad/', PaginaLegal.as_view(template_name='legal/privacidad.html'), name='legal_privacidad'),
    path('terminos/', PaginaLegal.as_view(template_name='legal/terminos.html'), name='legal_terminos'),
    path('eliminar-cuenta/', PaginaLegal.as_view(template_name='legal/eliminar_cuenta.html'),
         name='legal_eliminar_cuenta'),
]
