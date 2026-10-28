"""Botón "⏰ Lo llamo después" del aviso urgente (2.T1): `llamar_despues:<dígitos>`.

Programa `apps.bot.tasks.remind_callback` a 2 horas, registra una `Interaction`
`callback` si el teléfono es de un lead, y edita el aviso para que quede claro.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import current_app
from django.utils import timezone

from apps.bot import tasks, voice_alerts
from apps.bot.notifier import CALL_LATER_PREFIX
from apps.bot.router import Context, router
from apps.bot.text import clip, local_dt
from core.contracts import registry
from core.contracts.types import Button, ButtonRows, InteractionKind

log = logging.getLogger(__name__)

MARK_CALLBACK_TASK = "apps.voice.tasks.mark_callback_pending"


def _url_buttons(markup: dict | None) -> ButtonRows | None:
    """Los botones con URL del mensaje original (Llamar / WhatsApp), sin callbacks."""
    rows: ButtonRows = []
    for row in (markup or {}).get("inline_keyboard", []):
        kept = [Button(b["text"], url=b["url"]) for b in row if b.get("url")]
        if kept:
            rows.append(kept)
    return rows or None


@router.callback(CALL_LATER_PREFIX)
def call_later(ctx: Context) -> None:
    digits = "".join(ch for ch in ctx.callback_data[len(CALL_LATER_PREFIX):] if ch.isdigit())
    if not digits:
        ctx.answer("Botón inválido")
        return

    now = timezone.now()
    remind_at = now + timedelta(seconds=voice_alerts.CALLBACK_DELAY_SECONDS)
    who = voice_alerts.who_from_urgent(ctx.text)

    lead = None
    try:
        repo = registry.get_lead_repository()
        lead = repo.find_by_phone(digits)
        if lead is not None:
            repo.add_interaction(
                lead.id,
                InteractionKind.CALLBACK,
                f"Lo llamo después (recordatorio {local_dt(remind_at)})",
                origen="telegram",
                telefono=f"+{digits}",
                remind_at=remind_at.isoformat(),
            )
    except Exception:  # el recordatorio importa más que el historial
        log.exception("llamar_despues: no se pudo registrar la interacción de +%s", digits)

    if not who and lead is not None:
        who = lead.nombre

    try:  # 2.V5: marca el Call como pendiente de devolver (tarea de voz, por nombre)
        current_app.send_task(MARK_CALLBACK_TASK, args=[digits])
    except Exception:
        log.exception("llamar_despues: no se pudo marcar el Call de +%s", digits)

    try:
        tasks.remind_callback.apply_async(
            args=[digits], kwargs={"who": who}, countdown=voice_alerts.CALLBACK_DELAY_SECONDS
        )
    except Exception:
        log.exception("llamar_despues: no se pudo programar el recordatorio")
        ctx.answer("No pude programar el recordatorio")
        return

    ctx.answer("Te lo recuerdo en 2 horas")
    # `ctx.text` llega sin los escapes del Markdown original: se reenvía como texto plano.
    base = ctx.text or voice_alerts.reminder_text(digits, who, markdown=False)
    note = f"\n\n⏰ Lo llamo después: te lo recuerdo a las {local_dt(remind_at, '%H:%M')}"
    try:
        ctx.edit(
            clip(base, 4096 - len(note)) + note,
            _url_buttons(ctx.incoming.message.get("reply_markup")),
            plain=True,
        )
    except Exception:  # editar es cosmético
        log.exception("llamar_despues: no se pudo editar el aviso")
