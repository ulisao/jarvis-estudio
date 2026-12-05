"""Middleware del proyecto."""

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.dispatch import receiver
from django.http import Http404, HttpResponse
from django.http.request import split_domain_port

# Cloudflare agrega estos headers a todo request que entra por el túnel.
TUNNEL_HEADERS = ("HTTP_CF_RAY", "HTTP_CF_CONNECTING_IP")
# Rutas que no se sirven por el túnel (el panel cuelga del mismo bloqueo que el admin).
BLOCKED_PREFIXES = ("/admin", "/panel")

LOGIN_PATH = "/admin/login/"  # el panel también usa este login
LOGIN_FALLOS_MAX = 10
LOGIN_BLOQUEO_S = 15 * 60


def came_through_tunnel(request) -> bool:
    return any(h in request.META for h in TUNNEL_HEADERS)


def admin_host(request) -> bool:
    """El host del request está en `ADMIN_HOSTS` (los hostnames del túnel protegidos con Access)."""
    hosts = set(getattr(settings, "ADMIN_HOSTS", []) or [])
    if not hosts:
        return False
    domain, _ = split_domain_port(request.get_host())
    return domain in hosts


class BlockAdminViaTunnelMiddleware:
    """404 para `/admin/` y `/panel/` si el request viene por Cloudflare y el host no está en
    `ADMIN_HOSTS`. `ADMIN_VIA_TUNNEL=true` solo ya no alcanza (`manage.py check` avisa).

    Segunda capa: la primera es no publicar `/admin` en el dashboard del túnel (o publicarlo
    solo en un hostname con Cloudflare Access). Desde la LAN (`127.0.0.1:8000`) el admin y el
    panel siguen funcionando normal.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.path_info.startswith(BLOCKED_PREFIXES)
            and came_through_tunnel(request)
            and not admin_host(request)
        ):
            raise Http404
        return self.get_response(request)


# --- freno al login del admin -----------------------------------------------------------


def _ip(request) -> str:
    return (request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get("REMOTE_ADDR") or "").strip()


def _clave_fallos(request) -> str:
    return f"admin:login:fallos:{_ip(request)}"


@receiver(user_login_failed, dispatch_uid="jarvis_login_fallido")
def _login_fallido(sender, credentials=None, request=None, **kwargs):
    if request is None:
        return
    key = _clave_fallos(request)
    cache.add(key, 0, LOGIN_BLOQUEO_S)
    try:
        cache.incr(key)
    except ValueError:  # expiró entre add e incr
        cache.set(key, 1, LOGIN_BLOQUEO_S)


@receiver(user_logged_in, dispatch_uid="jarvis_login_ok")
def _login_ok(sender, request=None, user=None, **kwargs):
    if request is not None:
        cache.delete(_clave_fallos(request))


class AdminLoginThrottleMiddleware:
    """429 al POST del login después de `LOGIN_FALLOS_MAX` fallos desde la misma IP (15 min).
    Defensa extra: por el túnel el admin ya está detrás de Cloudflare Access."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.method == "POST"
            and request.path_info == LOGIN_PATH
            and (cache.get(_clave_fallos(request)) or 0) >= LOGIN_FALLOS_MAX
        ):
            return HttpResponse(
                "Demasiados intentos fallidos. Probá de nuevo en 15 minutos.",
                status=429,
                content_type="text/plain; charset=utf-8",
            )
        return self.get_response(request)
