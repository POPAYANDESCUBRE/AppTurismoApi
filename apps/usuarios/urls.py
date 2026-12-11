from django.urls import path

from .views import RestablecerContrasenaView, RestablecerListoView

urlpatterns = [
    path('restablecer/listo/', RestablecerListoView.as_view(), name='cuenta_restablecer_listo'),
    path('restablecer/<uidb64>/<token>/', RestablecerContrasenaView.as_view(), name='cuenta_restablecer'),
]
