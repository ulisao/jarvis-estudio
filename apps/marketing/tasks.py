"""Tareas Celery del agente de marketing (la lógica está en `pipeline.py`)."""

from __future__ import annotations

from celery import shared_task
from django.core.cache import cache

from . import pipeline


@shared_task(name="apps.marketing.tasks.generar_pieza")
def generar_pieza(pieza_id: int) -> int | None:
    """Genera una versión nueva de la pieza. Devuelve el id del `RenderPieza` (None: nada que hacer)."""
    try:
        render = pipeline.generar(pieza_id)
    finally:
        cache.delete(f"marketing:encolado:pieza:{pieza_id}")  # el panel deja de frenar el doble click
    return render.pk if render else None


@shared_task(name="apps.marketing.tasks.limpiar_renders_viejos")
def limpiar_renders_viejos() -> int:
    """Beat diario: borra renders rechazados o fallidos de más de 30 días (con sus archivos)."""
    return pipeline.limpiar_renders()


@shared_task(name="apps.marketing.tasks.proponer_ideas_semanales")
def proponer_ideas_semanales() -> list[int] | None:
    """Beat semanal (lunes a la mañana): ideas nuevas al banco. Devuelve los ids creados."""
    return pipeline.proponer_ideas_semana()
