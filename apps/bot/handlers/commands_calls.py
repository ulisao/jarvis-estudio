"""/llamadas (2.T2): últimas 10 llamadas del asistente de voz y gasto de voz del mes.

Arriba, si hay, la sección "Para devolver" (`calls_text.format_pending_callbacks`).
Cada llamada con lead trae un botón `ficha:<lead_id>` (handler de 1.T3).
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal

from django.utils import timezone

from apps.bot.brief import format_usd
from apps.bot.calls_text import call_name, format_call_line, format_pending_callbacks, month_minutes
from apps.bot.handlers.commands_leads import ficha_data
from apps.bot.router import Context, router
from apps.bot.telegram_api import MAX_TEXT
from apps.bot.text import clip, join_blocks
from core import costs
from core.contracts import registry
from core.contracts.types import Button, ButtonRows, Call

log = logging.getLogger(__name__)

RECENT = 10
MONTH_SCAN = 500  # llamadas que se miran para sumar los minutos del mes
VAPI_CALL_EST = Decimal("0.60")  # misma estimación que usa la voz para dejar entrar una llamada
PENDING_LIMIT = 1500  # la sección "Para devolver" no se come todo el mensaje
EMPTY = "📞 Todavía no hubo llamadas."


def voice_footer(call_log, now: datetime) -> str:
    """"🎙 Voz este mes: USD 1,23 · 14 min" + aviso si la voz está cortada por presupuesto."""
    try:
        usd = costs.month_by_provider(now).get("vapi", Decimal("0"))
        line = f"🎙 *Voz este mes:* USD {format_usd(usd)}"
    except Exception:
        log.exception("/llamadas: no se pudo leer el gasto de voz")
        line = "🎙 *Voz este mes:* ¿? (no pude leer el gasto)"
    try:
        start, end = costs.month_bounds(now)
        line += f" · {month_minutes(call_log.recent(MONTH_SCAN), start, end)} min"
    except Exception:
        log.exception("/llamadas: no se pudieron sumar los minutos del mes")
    try:
        if not costs.allow("vapi", VAPI_CALL_EST):
            line += "\n⛔ Voz cortada por presupuesto: el widget no atiende hasta el mes que viene."
    except Exception:
        log.exception("/llamadas: no se pudo consultar el presupuesto de voz")
    return line


def call_buttons(calls: list[Call]) -> ButtonRows | None:
    rows = [
        [Button(clip(f"📋 {call_name(c)}", 60), callback_data=ficha_data(c.lead_id))]
        for c in calls
        if c.lead_id
    ]
    return rows or None


def render_llamadas(call_log, now: datetime) -> tuple[str, ButtonRows | None]:
    recent = call_log.recent(RECENT)
    footer = voice_footer(call_log, now)
    if not recent:
        return f"{EMPTY}\n\n{footer}", None
    pending = format_pending_callbacks(call_log.pending_callbacks(), limit=PENDING_LIMIT)
    head = f"{pending}\n\n📞 *Últimas llamadas*" if pending else "📞 *Últimas llamadas*"
    body_limit = MAX_TEXT - len(footer) - 2
    body = join_blocks(head, (format_call_line(c) for c in recent), total=len(recent), sep="\n", limit=body_limit)
    return clip(f"{body}\n\n{footer}"), call_buttons(recent)


@router.command("llamadas", "Últimas llamadas del asistente de voz")
def llamadas(ctx: Context) -> None:
    try:
        text, buttons = render_llamadas(registry.get_call_log(), timezone.now())
    except Exception:
        log.exception("/llamadas: no se pudo leer el registro de llamadas")
        text, buttons = "⚠️ No pude leer las llamadas ahora (mirá los logs).", None
    ctx.reply(text, buttons)
