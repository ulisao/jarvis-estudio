"""Avisos a Ulises por Telegram cuando algo falla sin que nadie lo esté mirando (tareas de Celery).

`avisar(clave, texto)` manda como mucho un aviso por hora por `clave` (si no, una tarea que falla
cada 10 minutos llena el chat). Nunca lanza: si Telegram también falla, queda en el log.
"""

from __future__ import annotations

import logging

from celery.signals import task_failure
from django.core.cache import cache

from core.contracts import registry
from core.notify import escape_md

log = logging.getLogger(__name__)

AVISO_CADA_S = 60 * 60


def avisar(clave: str, texto: str, cada_s: int = AVISO_CADA_S) -> bool:
    """Manda `texto` si no se mandó otro aviso con la misma `clave` en `cada_s`. True si salió."""
    if not cache.add(f"alerta:{clave}", 1, cada_s):
        return False
    try:
        registry.get_notifier().send(texto)
    except Exception:
        log.exception("alertas: no se pudo avisar %s", clave)
        return False
    return True


@task_failure.connect(dispatch_uid="jarvis_tarea_fallida")
def tarea_fallida(sender=None, exception=None, **kwargs) -> None:
    """Cualquier tarea de Celery que termina con una excepción: aviso (uno por hora por tarea)."""
    nombre = getattr(sender, "name", None) or str(sender)
    avisar(
        f"tarea:{nombre}",
        f"⚠️ Falló la tarea `{nombre}`: {escape_md(type(exception).__name__)}. "
        "Mirá `docker compose logs worker`.",
    )
