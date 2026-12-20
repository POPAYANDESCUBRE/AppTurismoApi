from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView, TokenBlacklistView
from .views import AvatarView, RegistroView, CurrentUserView, LoginView
from .password_reset import ForgotPasswordView

urlpatterns = [
    # Auth endpoints
    path('auth/registro/', RegistroView.as_view(), name='auth_registro'),
    path('auth/login/', LoginView.as_view(), name='auth_login'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='auth_refresh'),
    path('auth/logout/', TokenBlacklistView.as_view(), name='auth_logout'),
    path('auth/forgot-password/', ForgotPasswordView.as_view(), name='auth_forgot_password'),
    
    # Current user
    path('me/', CurrentUserView.as_view(), name='current_user'),
    path('me/avatar/', AvatarView.as_view(), name='current_user_avatar'),
]
