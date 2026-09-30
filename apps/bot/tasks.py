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


@shared_task(name="apps.bot.tasks.remind_callback")
def remind_callback(digits: str, who: str = "") -> int | None:
    """Recordatorio de "Lo llamo después" (2.T1), programado con `countdown=7200`.
    Manda "⏰ Recordatorio: llamar a +<dígitos> (<quién>)" con botones Llamar/WhatsApp."""
    from core.contracts.types import Button

    from .voice_alerts import reminder_text

    buttons = [[Button("📞 Llamar", url=f"tel:+{digits}"), Button("💬 WhatsApp", url=f"https://wa.me/{digits}")]]
    try:
        return registry.get_notifier().send(reminder_text(digits, who), buttons).message_id
    except Exception:
        log.exception("remind_callback: no se pudo enviar el recordatorio")
        return None


@shared_task(name="apps.bot.tasks.notify_call_summary")
def notify_call_summary(call: dict) -> int | None:
    """Resumen de una llamada terminada (2.T1). Lo dispara 2.V3 con
    `send_task("apps.bot.tasks.notify_call_summary", args=[call_dict])`; el formato del
    dict está en `apps.bot.voice_alerts.call_from_dict`. Devuelve el `message_id`."""
    from . import voice_alerts

    try:
        return voice_alerts.notify_call_summary(voice_alerts.call_from_dict(call)).message_id
    except Exception:
        log.exception("notify_call_summary: no se pudo enviar el resumen")
        return None


@shared_task(name="apps.bot.tasks.build_and_report")
def build_and_report(kind: str, lead_id: int, chat_message_id: int | None = None) -> int | None:
    """Arma el borrador (3.T1) con el `service_builder` del registry y le manda a Ulises
    el link del preview y los campos `[COMPLETAR]`. Nunca lanza: los errores
    (`LeadNotFound`, `BudgetExceeded`, `ValueError`, cualquier otro) se avisan con un
    mensaje claro. `chat_message_id` es el mensaje "⏳ Armando…" (solo para logs).
    Devuelve el `message_id` del aviso (o None si falló el envío)."""
    from core.contracts.types import ServiceKind

    from . import build_text

    lead_name = ""
    try:
        service = ServiceKind(kind)
    except ValueError as exc:
        service = ServiceKind.NINGUNO
        text = build_text.error_text(service, lead_id, lead_name, exc)
    else:
        try:
            lead = registry.get_lead_repository().get(lead_id)
            lead_name = lead.nombre if lead else ""
        except Exception:
            log.exception("build_and_report: no se pudo leer el lead %s", lead_id)
        try:
            deliverable = registry.get_service_builder().build(service, lead_id)
            text = build_text.result_text(deliverable, lead_name or f"#{lead_id}")
        except Exception as exc:  # LeadNotFound, BudgetExceeded, ValueError u otro
            log.log(
                logging.WARNING if isinstance(exc, (KeyError, ValueError)) else logging.ERROR,
                "build_and_report(%s, %s, msg=%s) falló", kind, lead_id, chat_message_id, exc_info=True,
            )
            text = build_text.error_text(service, lead_id, lead_name, exc)
    try:
        return registry.get_notifier().send(text).message_id
    except Exception:
        log.exception("build_and_report: no se pudo enviar el resultado")
        return None
