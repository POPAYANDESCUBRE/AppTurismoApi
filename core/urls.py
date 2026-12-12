from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from .views import health_check

urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', health_check, name='health_check'),

    # Páginas legales públicas (política de privacidad, términos, borrado de cuenta)
    path('legal/', include('apps.legal.urls')),

    # Páginas de la cuenta (enlace del correo de recuperación de contraseña)
    path('cuenta/', include('apps.usuarios.urls')),

    # API v1 routes
    path('api/v1/', include('apps.usuarios.api.urls')),
    path('api/v1/', include('apps.lugaresturisticos.api.urls')),
    path('api/v1/', include('apps.restaurantes.api.urls')),
    path('api/v1/', include('apps.alojamientos.api.urls')),
    path('api/v1/', include('apps.eventos.api.urls')),
    path('api/v1/', include('apps.noticias.api.urls')),
    path('api/v1/', include('apps.gestiones.api.urls')),
    path('api/v1/', include('apps.mascota.api.urls')),
    path('api/v1/', include('apps.historial.api.urls')),
    path('api/v1/', include('apps.notificaciones.api.urls')),

    # API Documentation
    path('api/docs/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/docs/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]

# Imágenes subidas desde el admin (ImageField con upload_to='media/imagenes/...', guardadas en
# <repo>/media/). Solo en desarrollo: `static()` no añade nada con DEBUG=False. En producción hay
# que servirlas desde un almacenamiento propio (pendiente de decidir antes del despliegue: el disco
# de Railway se borra en cada despliegue).
urlpatterns += static('/media/', document_root=settings.BASE_DIR.parent / 'media')
