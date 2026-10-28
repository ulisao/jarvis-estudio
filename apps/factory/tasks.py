"""Tareas Celery de la Fábrica (3.F4). 3.T1 las dispara por nombre."""

from __future__ import annotations

from celery import shared_task

from core.contracts import registry
from core.contracts.types import ServiceKind


@shared_task(name="apps.factory.tasks.build_deliverable", soft_time_limit=1500, time_limit=1560)  # build de Node + Sonnet
def build_deliverable(kind: str, lead_id: int) -> int:
    """Arma el borrador con el `service_builder` activo y devuelve el id del `Deliverable`.
    Propaga `LeadNotFound`, `BudgetExceeded` y `ValueError` (kind `ninguno`)."""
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
