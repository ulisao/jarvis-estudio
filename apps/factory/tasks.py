"""Tareas Celery de la Fábrica (3.F4). 3.T1 las dispara por nombre."""

from __future__ import annotations

import logging

from celery import shared_task
from django.conf import settings

from core.contracts import registry
from core.contracts.types import ServiceKind

log = logging.getLogger(__name__)


@shared_task(name="apps.factory.tasks.build_deliverable", soft_time_limit=1500, time_limit=1560)  # build de Node + Sonnet
def build_deliverable(kind: str, lead_id: int) -> int | None:
    """Arma el borrador con el `service_builder` activo y devuelve el id del `Deliverable`
    (`None` sin hacer nada si `FABRICA_ACTIVA=false`). Propaga `LeadNotFound`,
    `BudgetExceeded` y `ValueError` (kind `ninguno`)."""
    if not getattr(settings, "FABRICA_ACTIVA", False):
        log.warning("build_deliverable(%s, %s): la Fábrica está apagada; no se arma", kind, lead_id)
        return None
    deliverable = registry.get_service_builder().build(ServiceKind(kind), int(lead_id))
    return deliverable.id


@shared_task(name="apps.factory.tasks.purge_old_previews")
def purge_old_previews() -> int:
    """Borra de Cloudflare Pages los previews con más de 60 días. Beat propuesto: diaria,
    `crontab(hour=3, minute=45)`. Devuelve cuántos borró."""
    from .builder import purge_old_builds, purge_old_previews as purge

    try:
        return purge()
    finally:
        purge_old_builds()  # carpetas locales de builds/ con el mismo umbral
