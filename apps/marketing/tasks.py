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


@shared_task(name="apps.marketing.tasks.radar_semanal", soft_time_limit=600, time_limit=660)
def radar_semanal() -> int | None:
    """Beat semanal (domingo 21:10): radar de competencia + brief. Devuelve el id del brief."""
    from . import radar

    brief = radar.radar_semanal()
    return brief.pk if brief else None


@shared_task(name="apps.marketing.tasks.sincronizar_metricas_ig")
def sincronizar_metricas_ig() -> int | None:
    """Beat diario (05:10): métricas del Instagram del estudio. Devuelve cuántas publicaciones leyó."""
    import logging

    from . import instagram_api

    if not instagram_api.configurado():
        return None
    try:
        return instagram_api.sincronizar().publicaciones
    except instagram_api.InstagramApiError as exc:
        logging.getLogger(__name__).warning("métricas de Instagram: %s", exc)
        from . import radar

        radar._avisar(f"⚠️ No pude traer las métricas de Instagram: {exc}")
        return None
