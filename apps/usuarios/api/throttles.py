"""
Rate limiting y bloqueo temporal de cuentas para los endpoints de autenticación.

- Throttles por IP (scopes definidos en REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']).
- LoginLockout: tras N intentos fallidos se bloquea el login de esa cuenta durante
  BLOQUEO_SEGUNDOS. Se cuenta por (cuenta + IP) con umbral bajo y por cuenta global
  con umbral alto, para que un atacante desde una IP no pueda bloquear fácilmente
  a la víctima, pero un ataque distribuido contra una cuenta también se frene.

Los contadores viven en la caché de Django: en producción debe ser compartida entre
workers (DatabaseCache/Redis), si no cada worker cuenta por separado.
"""
import hashlib

from django.core.cache import cache
from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle


class LoginRateThrottle(SimpleRateThrottle):
    """Limita peticiones de login por IP (autenticado o no)."""
    scope = 'login'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class RegistroRateThrottle(AnonRateThrottle):
    """Limita creación de cuentas por IP."""
    scope = 'registro'


class RecuperarContrasenaRateThrottle(AnonRateThrottle):
    """Limita solicitudes de recuperación de contraseña por IP."""
    scope = 'recuperar'


class AvatarRateThrottle(SimpleRateThrottle):
    """Limita las subidas de foto de perfil por usuario (cada una procesa una imagen de hasta 10 MB)."""
    scope = 'avatar'

    def get_cache_key(self, request, view):
        if request.method != 'POST':
            return None  # quitar la foto no cuesta nada
        return self.cache_format % {'scope': self.scope, 'ident': request.user.pk}


class LoginLockout:
    MAX_FALLOS_CUENTA_IP = 5
    MAX_FALLOS_CUENTA = 20
    BLOQUEO_SEGUNDOS = 15 * 60

    def __init__(self, correo, ip):
        correo = (correo or '').strip().lower()
        self._keys = {
            self._key('cuenta_ip', correo, ip or ''): self.MAX_FALLOS_CUENTA_IP,
            self._key('cuenta', correo): self.MAX_FALLOS_CUENTA,
        }

    @staticmethod
    def _key(tipo, *partes):
        # Hash para no guardar correos/IPs en claro en la tabla de caché
        digest = hashlib.sha256('|'.join(partes).encode()).hexdigest()
        return f'login_fallos:{tipo}:{digest}'

    def esta_bloqueado(self):
        valores = cache.get_many(list(self._keys))
        return any(valores.get(k, 0) >= limite for k, limite in self._keys.items())

    def registrar_fallo(self):
        for key in self._keys:
            # add() solo crea si no existe: la ventana empieza en el primer fallo
            if not cache.add(key, 1, timeout=self.BLOQUEO_SEGUNDOS):
                try:
                    cache.incr(key)
                except ValueError:  # expiró entre add() e incr()
                    cache.add(key, 1, timeout=self.BLOQUEO_SEGUNDOS)

    def reiniciar(self):
        cache.delete_many(list(self._keys))
