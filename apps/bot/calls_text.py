"""Formato de llamadas de voz para Telegram (2.T2). Funciones puras (sin DB ni red):
las usa `/llamadas` y las puede reutilizar el brief unificado (4.T1).

    from apps.bot.calls_text import format_pending_callbacks
    text = format_pending_callbacks(registry.get_call_log().pending_callbacks())
    # "" si no hay pendientes

Todo el texto sale en Markdown legacy de Telegram (texto libre escapado).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from core.contracts.types import Call

from .brief import escape_md, format_usd
from .telegram_api import MAX_TEXT
from .text import clip, join_blocks, local_dt

RESULT_LABELS = {
    "derivado_ahora": "🔴 Derivada en vivo",
    "callback_agendado": "🔁 Pidió que lo llamen",
    "abandono": "👋 Cortó",
    "sin_datos": "❔ Sin datos",
}
NO_NAME = "sin nombre"
PENDING_TITLE = "📌 *Para devolver*"
SUMMARY_MAX = 90  # caracteres del resumen en "Para devolver"


def mmss(seconds: int | None) -> str:
    """`205` -> `"3:25"`."""
    minutes, secs = divmod(max(int(seconds or 0), 0), 60)
    return f"{minutes}:{secs:02d}"


def result_label(resultado: str) -> str:
    return RESULT_LABELS.get(resultado or "", escape_md(resultado) if resultado else RESULT_LABELS["sin_datos"])


def call_name(call: Call) -> str:
    return (call.nombre or "").strip() or NO_NAME


def format_call_line(call: Call) -> str:
    """"• 26/09 18:14 · Ana · 3:25 · USD 0,42 · 🔁 Pidió que lo llamen ⚠️"."""
    parts = [
        local_dt(call.created_at) or "¿fecha?",
        escape_md(clip(call_name(call), 60)),
        mmss(call.duracion_seg),
        f"USD {format_usd(Decimal(call.costo_usd or 0))}",
        result_label(call.resultado),
    ]
    line = "• " + " · ".join(parts)
    if call.callback_pendiente:
        line += " ⚠️"
    return line


def format_pending_line(call: Call) -> str:
    """"• Ana · +54 9 3492 55-5555 · desde 26/09 18:14\\n   _resumen corto_"."""
    parts = [escape_md(clip(call_name(call), 60))]
    if call.telefono:
        parts.append(escape_md(call.telefono))
    when = local_dt(call.created_at)
    if when:
        parts.append(f"desde {when}")
    line = "• " + " · ".join(parts)
    resumen = (call.resumen or "").strip().replace("\n", " ")
    if resumen:
        line += f"\n   {escape_md(clip(resumen, SUMMARY_MAX))}"
    return line


def format_pending_callbacks(calls: Iterable[Call], limit: int = MAX_TEXT) -> str:
    """Sección "📌 Para devolver (N)" con una línea por llamada pendiente (en el orden
    recibido: `pending_callbacks()` trae la más vieja primero). "" si no hay ninguna.
    No supera `limit` caracteres (si no entran todas, cierra con "… y N más")."""
    calls = list(calls)
    if not calls:
        return ""
    head = f"{PENDING_TITLE} ({len(calls)})"
    return join_blocks(head, (format_pending_line(c) for c in calls), total=len(calls), sep="\n", limit=limit)


def month_minutes(calls: Iterable[Call], start, end) -> int:
    """Minutos (redondeados hacia arriba) de las llamadas con `created_at` en [start, end)."""
    seconds = sum(int(c.duracion_seg or 0) for c in calls if c.created_at and start <= c.created_at < end)
    return -(-seconds // 60)
