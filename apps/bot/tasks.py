"""Tareas Celery del bot.

`daily_brief` corre lunes a viernes 08:00 (America/Argentina/Cordoba); la entrada de
`beat_schedule` la agrega el Despachante en `core/` (ver reporte de 1.T2).
"""

from __future__ import annotations

import logging

from celery import shared_task
from django.utils import timezone

from core.contracts import registry

from . import brief

log = logging.getLogger(__name__)


@shared_task(name="apps.bot.tasks.daily_brief")
def daily_brief() -> int | None:
    """Manda el brief de leads a Ulises. Devuelve el `message_id` (o None si falló el envío)."""
    now = timezone.now()
    try:
        text, buttons = brief.build_lead_brief(registry.get_lead_repository(), now)
    except Exception:  # el repo falló: avisar igual, con el gasto del mes
        log.exception("daily_brief: no se pudo armar el brief de leads")
        text = "\n\n".join(
            [brief.header(now), "⚠️ No pude leer los leads hoy (mirá los logs).", brief.budget_line(now)]
        )
        buttons = None
    try:
        return registry.get_notifier().send(text, buttons).message_id
    except Exception:
        log.exception("daily_brief: no se pudo enviar el brief")
        return None
