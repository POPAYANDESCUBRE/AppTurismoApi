from django.urls import path

from .views import PaginaLegal

urlpatterns = [
    path('privacidad/', PaginaLegal.as_view(template_name='legal/privacidad.html'), name='legal_privacidad'),
    path('terminos/', PaginaLegal.as_view(template_name='legal/terminos.html'), name='legal_terminos'),
    path('cookies/', PaginaLegal.as_view(template_name='legal/cookies.html'), name='legal_cookies'),
    path('eliminar-cuenta/', PaginaLegal.as_view(template_name='legal/eliminar_cuenta.html'),
         name='legal_eliminar_cuenta'),
]
