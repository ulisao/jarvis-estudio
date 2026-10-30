"""Brief diario de leads (1.T2): armado del mensaje, funciones puras.

    text, buttons = build_lead_brief(repo, now)
    get_notifier().send(text, buttons)

El mensaje es un solo `sendMessage` en Markdown legacy: encabezado, hasta 5 leads
(de `pending_for_brief(5)`) y la línea de gasto del mes. Cada lead tiene su fila de
botones `lead:<id>:contactar|descartar|mastarde` (los atiende `handlers/leads.py`).

Cuando un botón se toca, el handler vuelve a renderizar el mensaje con
`render_lead_brief(..., handled=...)`: la fila del lead pasa a un único botón
`lead:<id>:ok` que muestra el estado nuevo. Así el propio teclado del mensaje guarda
qué leads había y cuáles ya se resolvieron (ver `brief_ids_from_markup`).

Pensado para crecer en 4.T1 (brief unificado): `lead_section`, `budget_line` y
`header` son piezas sueltas que se pueden recombinar con otras secciones.
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from django.conf import settings

from core.contracts.ports import LeadRepository
from core.contracts.types import Button, ButtonRows, Lead, LeadStatus, ServiceKind
from core.notify import escape_md as core_escape_md

log = logging.getLogger(__name__)

BRIEF_SIZE = 5
CALLBACK_PREFIX = "lead:"
# acción del callback -> estado nuevo
ACTIONS: dict[str, LeadStatus] = {
    "contactar": LeadStatus.CONTACTAR,
    "descartar": LeadStatus.DESCARTADO,
    "mastarde": LeadStatus.MAS_TARDE,
}
DONE_ACTION = "ok"  # botón de una fila ya resuelta (solo muestra el estado)
MAS_TARDE_DAYS = 7

SERVICE_LABELS: dict[ServiceKind, str] = {
    ServiceKind.LANDING: "Landing",
    ServiceKind.BOT_WHATSAPP: "Bot de WhatsApp",
    ServiceKind.RECEPCIONISTA: "Recepcionista de voz",
    ServiceKind.NINGUNO: "Ninguno",
}
WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
EMPTY_TEXT = "Sin leads nuevos hoy."
IG_HINT = "📸 Tip: /ig <id> @usuario para que la landing tome su estética"



def local_tz() -> ZoneInfo:
    return ZoneInfo(settings.TIME_ZONE)


escape_md = core_escape_md  # vive en core.notify: lo usan también las apps que no importan apps.bot


def callback_data(lead_id: int, action: str) -> str:
    return f"{CALLBACK_PREFIX}{lead_id}:{action}"


def parse_callback(data: str) -> tuple[int, str] | None:
    """`"lead:12:contactar"` -> `(12, "contactar")`; `None` si no tiene esa forma."""
    parts = data.split(":")
    if len(parts) != 3 or parts[0] + ":" != CALLBACK_PREFIX:
        return None
    try:
        lead_id = int(parts[1])
    except ValueError:
        return None
    return lead_id, parts[2]


def format_usd(amount: Decimal) -> str:
    """`Decimal("3.456")` -> `"3,46"` (coma decimal, 2 decimales)."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def budget_line(now: datetime | None = None) -> str:
    """"💰 Gasto del mes: USD 0,42 de 10,00", más lo que tiene tope propio (Apify, si gastó) y el
    aviso cuando pasó el corte (desde ahí solo sigue Haiku). Nunca lanza."""
    from core import costs

    budget = format_usd(Decimal(str(settings.MONTHLY_BUDGET_USD)))
    try:
        total = costs.month_total_general(now)  # sin Apify: tiene su tope propio
        by_provider = costs.month_by_provider(now)
    except Exception:  # DB caída, etc.: el brief sale igual
        log.exception("no se pudo calcular el gasto del mes")
        return f"💰 Gasto del mes: no disponible (presupuesto USD {budget})"
    parts = [f"💰 Gasto del mes: USD {format_usd(total)} de {budget}"]
    cap = costs.provider_cap("apify")
    if cap is not None and by_provider.get("apify"):
        parts.append(f"Apify USD {format_usd(by_provider['apify'])} de {format_usd(cap)}")
    hard_stop = Decimal(str(settings.BUDGET_HARD_STOP_USD))
    if hard_stop <= total < Decimal(str(settings.MONTHLY_BUDGET_USD)):
        parts.append(f"⚠️ pasó los USD {format_usd(hard_stop)}: solo sigue Haiku")
    return " · ".join(parts)


def header(now: datetime) -> str:
    local = now.astimezone(local_tz())
    return f"☀️ *Brief de leads* — {WEEKDAYS[local.weekday()]} {local:%d/%m}"


def status_label(lead: Lead) -> str:
    """Cómo se muestra un lead ya resuelto desde el brief."""
    if lead.status == LeadStatus.CONTACTAR:
        return "✅ Para contactar"
    if lead.status == LeadStatus.DESCARTADO:
        return "❌ Descartado"
    if lead.status == LeadStatus.MAS_TARDE:
        if lead.next_action_at:
            return f"⏰ Más tarde (vuelve el {lead.next_action_at.astimezone(local_tz()):%d/%m})"
        return "⏰ Más tarde"
    return f"Estado: {lead.status.value}"


def lead_block(n: int, lead: Lead | None, lead_id: int | None = None, done: bool = False) -> str:
    """Bloque de texto de un lead (número `n` en el brief)."""
    if lead is None:
        return f"*{n}.* (el lead #{lead_id} ya no existe)"
    score = f"*{lead.score}*/100" if lead.score is not None else "sin score"
    lines = [f"*{n}.* {escape_md(lead.nombre)} · {score}"]
    place = " · ".join(escape_md(x) for x in (lead.rubro, lead.localidad) if x)
    if place:
        lines.append(place)
    if lead.motivo:
        lines.append(f"💡 {escape_md(lead.motivo)}")
    if lead.servicio_sugerido:
        label = SERVICE_LABELS.get(lead.servicio_sugerido, str(lead.servicio_sugerido))
        lines.append(f"🛠 Servicio: {label}")
    if lead.maps_url:
        lines.append(f"📍 [Ver en Maps]({lead.maps_url})")
    if done:
        lines.append(f"→ {status_label(lead)}")
    return "\n".join(lines)


def lead_buttons(n: int, lead_id: int, lead: Lead | None = None, done: bool = False) -> list[Button]:
    """Fila de botones de un lead: las 3 acciones, o un único botón de estado si ya
    se resolvió."""
    if done:
        text = f"{n}. {status_label(lead)}" if lead else f"{n}. (no existe)"
        return [Button(text, callback_data=callback_data(lead_id, DONE_ACTION))]
    return [
        Button(f"{n}. ✅ Contactar", callback_data=callback_data(lead_id, "contactar")),
        Button("❌ Descartar", callback_data=callback_data(lead_id, "descartar")),
        Button("⏰ En 7 días", callback_data=callback_data(lead_id, "mastarde")),
    ]


def lead_section(
    entries: Iterable[tuple[int, Lead | None]], done_ids: Iterable[int] = ()
) -> tuple[str, ButtonRows]:
    """Bloques + filas de botones para `(lead_id, lead)` en orden."""
    done = set(done_ids)
    entries = list(entries)
    blocks: list[str] = []
    rows: ButtonRows = []
    for n, (lead_id, lead) in enumerate(entries, start=1):
        is_done = lead is None or lead_id in done
        blocks.append(lead_block(n, lead, lead_id, done=is_done))
        rows.append(lead_buttons(n, lead_id, lead, done=is_done))
    if settings.FABRICA_ACTIVA and any(lead is not None and not lead.instagram for _, lead in entries):
        blocks.append(IG_HINT)
    return "\n\n".join(blocks), rows


def render_lead_brief(
    entries: list[tuple[int, Lead | None]],
    now: datetime,
    done_ids: Iterable[int] = (),
    spend_now: datetime | None = None,
) -> tuple[str, ButtonRows | None]:
    """Mensaje completo: encabezado, leads (o "Sin leads nuevos hoy") y gasto del mes."""
    parts = [header(now)]
    buttons: ButtonRows | None = None
    if entries:
        body, buttons = lead_section(entries, done_ids)
        parts.append(body)
    else:
        parts.append(EMPTY_TEXT)
    parts.append(budget_line(spend_now or now))
    return "\n\n".join(parts), buttons


def build_lead_brief(repo: LeadRepository, now: datetime) -> tuple[str, ButtonRows | None]:
    """Brief del día con el top `BRIEF_SIZE` de `pending_for_brief`."""
    leads = repo.pending_for_brief(BRIEF_SIZE, now=now)
    return render_lead_brief([(lead.id, lead) for lead in leads], now)


def brief_ids_from_markup(markup: dict[str, Any] | None) -> tuple[list[int], set[int]]:
    """Del `reply_markup` crudo de un mensaje del brief: ids de leads en orden, y
    cuáles ya estaban resueltos (fila con botón `ok`). Listas vacías si no es un brief."""
    ids: list[int] = []
    done: set[int] = set()
    for row in (markup or {}).get("inline_keyboard", []) or []:
        for button in row:
            parsed = parse_callback(str(button.get("callback_data") or ""))
            if parsed is None:
                continue
            lead_id, action = parsed
            if lead_id not in ids:
                ids.append(lead_id)
            if action == DONE_ACTION:
                done.add(lead_id)
    return ids, done
