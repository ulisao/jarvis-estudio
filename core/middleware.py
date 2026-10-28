"""Middleware del proyecto."""

from django.conf import settings
from django.http import Http404

# Cloudflare agrega estos headers a todo request que entra por el túnel.
TUNNEL_HEADERS = ("HTTP_CF_RAY", "HTTP_CF_CONNECTING_IP")
# Rutas que no se sirven por el túnel (el panel cuelga del mismo bloqueo que el admin).
BLOCKED_PREFIXES = ("/admin", "/panel")


def came_through_tunnel(request) -> bool:
    return any(h in request.META for h in TUNNEL_HEADERS)


class BlockAdminViaTunnelMiddleware:
    """404 para `/admin/` y `/panel/` si el request viene por Cloudflare (salvo ADMIN_VIA_TUNNEL=true).

    Segunda capa: la primera es no publicar `/admin` en el dashboard del túnel.
    Desde la LAN (`127.0.0.1:8000`) el admin y el panel siguen funcionando normal.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            not getattr(settings, "ADMIN_VIA_TUNNEL", False)
            and request.path.startswith(BLOCKED_PREFIXES)
            and came_through_tunnel(request)
        ):
            raise Http404
        return self.get_response(request)
