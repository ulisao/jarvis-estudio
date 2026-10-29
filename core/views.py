"""Vistas de infraestructura del proyecto (no de negocio)."""

import logging

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

log = logging.getLogger(__name__)


def _probar_base() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def _probar_cache() -> None:
    cache.set("healthz:ping", "1", 30)
    if cache.get("healthz:ping") != "1":
        raise RuntimeError("la cache no devolvió lo que se guardó")


def _estado(probar) -> str:
    try:
        probar()
    except Exception:  # el detalle va al log, nunca a la respuesta (es pública)
        log.exception("healthz: falló %s", probar.__name__)
        return "error"
    return "ok"


@require_GET
def healthz(request):
    """Liveness para el túnel y monitoreo: 200 si Django atiende. Sin DB, sin auth.
    `?deep=1` además prueba la base y Redis: 503 si alguno falla (sin detalles)."""
    if request.GET.get("deep") != "1":
        return JsonResponse({"status": "ok"})
    partes = {"db": _estado(_probar_base), "cache": _estado(_probar_cache)}
    ok = all(v == "ok" for v in partes.values())
    return JsonResponse({"status": "ok" if ok else "error", **partes}, status=200 if ok else 503)
