"""Tareas Celery del agente de marketing (la lógica está en `pipeline.py`)."""

from __future__ import annotations

from celery import shared_task
from django.core.cache import cache

from . import pipeline


# Sin límite propio heredaba el global de 5 min (CELERY_TASK_SOFT_TIME_LIMIT) y un reel no entra:
# guion + crítico (~1 min), voz y Whisper (la 1.ª vez baja el modelo) y el render de Remotion, que
# solo puede tardar hasta MARKETING_RENDER_TIMEOUT_S (25 min). 2026-12-15: SoftTimeLimitExceeded.
@shared_task(name="apps.marketing.tasks.generar_pieza", soft_time_limit=2400, time_limit=2520)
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


@shared_task(name="apps.marketing.tasks.radar_semanal", soft_time_limit=1500, time_limit=1560)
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
        leidas = instagram_api.sincronizar().publicaciones
        from . import plan

        plan.marcar_publicados()
        return leidas
    except instagram_api.InstagramApiError as exc:
        logging.getLogger(__name__).warning("métricas de Instagram: %s", exc)
        from . import radar

        radar._avisar(f"⚠️ No pude traer las métricas de Instagram: {exc}")
        return None


@shared_task(name="apps.marketing.tasks.guiones_reels_semana")
def guiones_reels_semana() -> list[int] | None:
    """Beat semanal (lunes 08:20): guiones para los reels hablados de Ulises. Devuelve los ids."""
    from . import guiones

    return [g.pk for g in guiones.escribir_semana()] or None


@shared_task(name="apps.marketing.tasks.generar_piezas_semana", soft_time_limit=1800, time_limit=1900)
def generar_piezas_semana() -> list[int] | None:
    """Beat semanal (lunes 08:40): renderiza las ideas nuevas (carrusel/historia) del banco."""
    return pipeline.generar_piezas_semana() or None


@shared_task(name="apps.marketing.tasks.entrega_semanal", soft_time_limit=1800, time_limit=1900)
def entrega_semanal() -> str | None:
    """Beat semanal (lunes 10:00): arma la carpeta de Drive de la semana. Devuelve el link."""
    from . import entrega

    e = entrega.entregar_semana()
    return e.link if e else None


@shared_task(name="apps.marketing.tasks.procesar_videos_entrada", soft_time_limit=3300, time_limit=3500)
def procesar_videos_entrada() -> list[int] | None:
    """Beat cada 30 min: edita los videos crudos que Ulises dejó en Drive/Entrada."""
    from . import entrega

    return [v.pk for v in entrega.procesar_entrada()] or None


@shared_task(name="apps.marketing.tasks.limpiar_videos")
def limpiar_videos() -> int:
    """Beat diario: borra los archivos locales de videos editados de más de 30 días."""
    from . import entrega

    return entrega.limpiar_videos()


@shared_task(name="apps.marketing.tasks.plan_semanal")
def plan_semanal() -> list[int] | None:
    """Beat semanal (lunes 08:50): plan de publicación (días, horas y formato) + aviso por Telegram."""
    from . import plan

    slots = plan.generar_plan()
    if slots:
        # Toda la semana: cada carrusel e historia del plan queda generado para aprobar.
        preparar_piezas.delay(min(s.fecha for s in slots).isoformat(), max(s.fecha for s in slots).isoformat())
    return [s.pk for s in slots] or None


@shared_task(name="apps.marketing.tasks.preparar_piezas", soft_time_limit=3300, time_limit=3500)
def preparar_piezas(desde: str | None = None, hasta: str | None = None) -> dict | None:
    """Beat 13:00 y 18:00 (y después del plan): genera o reintenta la pieza de cada lugar del plan
    de hoy a pasado mañana, para que a la noche esté todo lo de mañana para aprobar."""
    from datetime import date

    from . import preparar

    res = preparar.preparar(
        date.fromisoformat(desde) if desde else None, date.fromisoformat(hasta) if hasta else None
    )
    return {"listas": res.listas, "fallidas": len(res.fallidas), "sin_pieza": res.sin_pieza}


@shared_task(name="apps.marketing.tasks.recordatorio_publicar")
def recordatorio_publicar() -> int:
    """Beat diario (09:00): qué toca publicar hoy según el plan."""
    from . import plan

    return plan.recordatorio_del_dia()


@shared_task(name="apps.marketing.tasks.publicar_programadas")
def publicar_programadas() -> int:
    """Beat cada 5 min: sube a Instagram lo aprobado cuya hora llegó (solo con IG_PUBLICAR_ACTIVO)."""
    from . import publicar

    return publicar.publicar_pendientes()


@shared_task(name="apps.marketing.tasks.publicar_una")
def publicar_una(prog_id: int) -> str:
    """Botón "Publicar ahora" del panel."""
    from . import publicar

    if not publicar.activo():
        return "inactivo"
    return publicar.publicar(prog_id).estado


@shared_task(name="apps.marketing.tasks.enviar_tiktok")
def enviar_tiktok() -> int:
    """Beat cada 5 min: manda a la bandeja de TikTok lo aprobado cuya hora llegó (solo con TIKTOK_ACTIVO)."""
    from . import tiktok

    return tiktok.enviar_pendientes()


@shared_task(name="apps.marketing.tasks.enviar_tiktok_uno")
def enviar_tiktok_uno(envio_id: int) -> str:
    """Botón "Reintentar" del panel."""
    from . import tiktok

    return tiktok.enviar(envio_id).estado
