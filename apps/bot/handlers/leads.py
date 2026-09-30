"""Botones del brief de leads (1.T2): `lead:<id>:contactar|descartar|mastarde|ok`.

Solo cambian el estado en el CRM. **Nada se envía al comercio**: "Contactar" deja el
lead en `contactar` y Ulises lo contacta a mano (Ley 26.951, Registro No Llame).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as dt_timezone

from django.utils import timezone

from apps.bot import brief, unified
from apps.bot.router import Context, router
from core.contracts import registry
from core.contracts.ports import LeadNotFound
from core.contracts.types import InteractionKind, LeadStatus

log = logging.getLogger(__name__)


def _message_date(ctx: Context, fallback: datetime) -> datetime:
    ts = ctx.incoming.message.get("date")
    if ts:
        return datetime.fromtimestamp(int(ts), tz=dt_timezone.utc)
    return fallback


def _refresh_brief(ctx: Context, repo, now: datetime, lead_id: int) -> None:
    """Re-renderiza el mensaje del brief con el lead `lead_id` ya resuelto."""
    ids, done = brief.brief_ids_from_markup(ctx.incoming.message.get("reply_markup"))
    if lead_id not in ids:
        return  # el botón no vino de un mensaje de brief: no hay nada que editar
    done.add(lead_id)
    data = unified.gather(now)
    data.leads, data.leads_ok = [(i, repo.get(i)) for i in ids], True
    summary = unified.summary_from_text(ctx.incoming.message.get("text"))
    text, buttons = unified.render_unified_brief(data, _message_date(ctx, now), summary, done, spend_now=now)
    ctx.edit(text, buttons)


def apply_action(repo, lead_id: int, status: LeadStatus, now: datetime, origen: str = "brief"):
    """Cambia el estado (con `next_action_at` a 7 días si es "más tarde") y registra
    una `Interaction` `estado`. Lanza `LeadNotFound`. Lo usan el brief y la ficha (1.T3)."""
    next_action_at = now + timedelta(days=brief.MAS_TARDE_DAYS) if status == LeadStatus.MAS_TARDE else None
    lead = repo.set_status(lead_id, status, next_action_at)
    try:
        repo.add_interaction(
            lead_id,
            InteractionKind.ESTADO,
            f"{origen.capitalize()}: {status.value}",
            origen=origen,
            status=status.value,
            next_action_at=next_action_at.isoformat() if next_action_at else None,
        )
    except Exception:  # el cambio de estado ya quedó; el historial es secundario
        log.exception("no se pudo registrar la interacción del lead %s", lead_id)
    return lead


@router.callback(brief.CALLBACK_PREFIX)
def lead_button(ctx: Context) -> None:
    parsed = brief.parse_callback(ctx.callback_data)
    if parsed is None:
        ctx.answer("Botón inválido")
        return
    lead_id, action = parsed
    repo = registry.get_lead_repository()

    if action == brief.DONE_ACTION:
        lead = repo.get(lead_id)
        ctx.answer(brief.status_label(lead) if lead else "Ese lead ya no existe")
        return

    status = brief.ACTIONS.get(action)
    if status is None:
        ctx.answer("Acción no disponible")
        return

    now = timezone.now()
    try:
        lead = apply_action(repo, lead_id, status, now)
    except LeadNotFound:
        ctx.answer("Ese lead ya no existe (¿lo borraron del CRM?)")
        return

    ctx.answer(f"{lead.nombre[:150]}: {brief.status_label(lead)}")
    try:
        _refresh_brief(ctx, repo, now, lead_id)
    except Exception:  # editar es cosmético: el estado ya cambió
        log.exception("no se pudo editar el mensaje del brief")
