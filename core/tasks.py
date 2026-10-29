"""Tareas de infraestructura (no de negocio)."""

from __future__ import annotations

import logging

import httpx
from celery import shared_task
from django.conf import settings
from django.db import connection

log = logging.getLogger(__name__)


def _base_ok() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        log.exception("ping_healthcheck: la base no responde")
        return False
    return True


@shared_task(name="core.tasks.ping_healthcheck", ignore_result=True)
def ping_healthcheck() -> bool:
    """Beat cada 10 min: si hay `HEALTHCHECK_PING_URL` (healthchecks.io o parecido), avisa que beat,
    Redis, el worker y la base andan; con la base caída avisa a `<url>/fail`. El monitor manda un
    mail si deja de llegar, o sea también si se cae el servidor entero. True si todo anduvo."""
    url = (getattr(settings, "HEALTHCHECK_PING_URL", "") or "").rstrip("/")
    if not url:
        return False
    ok = _base_ok()
    try:
        httpx.get(url if ok else f"{url}/fail", timeout=10)
    except httpx.HTTPError as exc:
        log.warning("ping_healthcheck: no se pudo avisar al monitor (%s)", type(exc).__name__)
        return False
    return ok
