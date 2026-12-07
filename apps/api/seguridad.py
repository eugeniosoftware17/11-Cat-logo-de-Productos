"""Quién puede consultar la API y cuántas veces."""
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission
from rest_framework.throttling import SimpleRateThrottle

from apps.alojamiento.models import ClaveAlojamiento
from apps.catalogo.models import ClaveAPI


class AutenticacionClave(BaseAuthentication):
    """Lee el header X-API-Key. Las claves del catálogo solo sirven en la API del catálogo."""
    modelo = ClaveAPI

    def authenticate(self, request):
        clave = request.headers.get('X-API-Key', '').strip()
        if not clave:
            return None
        encontrada = self.modelo.objects.filter(huella=self.modelo.calcular_huella(clave), activa=True).first()
        if not encontrada:
            raise AuthenticationFailed('Clave de API inválida o desactivada.')
        return None, encontrada

    def authenticate_header(self, request):
        return 'X-API-Key'


class TieneClave(BasePermission):
    modelo = ClaveAPI

    def has_permission(self, request, view):
        return isinstance(request.auth, self.modelo)


class AutenticacionAlojamiento(AutenticacionClave):
    """Las claves del alojamiento solo sirven en /api/alojamiento/."""
    modelo = ClaveAlojamiento


class TieneClaveAlojamiento(TieneClave):
    modelo = ClaveAlojamiento


class LimitePorClave(SimpleRateThrottle):
    scope = 'clave'

    def get_cache_key(self, request, view):
        return f'limite-api-{request.auth._meta.model_name}-{request.auth.pk}' if request.auth else None
