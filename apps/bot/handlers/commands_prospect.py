"""/buscar ahora (1.T3): dispara la prospección semanal a mano, con confirmación.

La tarea es de 1.D4 (`apps/leads`); se encola **por nombre** con `send_task`, sin
importar `apps.leads`. Botones: `prospect:confirm` / `prospect:cancel`.
"""

from __future__ import annotations

import logging

from celery import current_app
from django.utils import timezone

from apps.bot.handlers.commands_costs import places_requests_left
from apps.bot.router import Context, router
from core import costs
from core.contracts.types import Button

log = logging.getLogger(__name__)

PROSPECT_TASK = "apps.leads.tasks.prospect_weekly"
PREFIX = "prospect:"
CONFIRM = "prospect:confirm"
CANCEL = "prospect:cancel"


@router.command("buscar", "Buscar leads nuevos ya: /buscar ahora")
def buscar(ctx: Context) -> None:
    if ctx.args.strip().lower() != "ahora":
        ctx.reply("Uso: /buscar ahora — corre la prospección semanal ya (pide confirmación).")
        return
    lines = ["🔎 ¿Corro la prospección ahora? Busca en Google Places con todos los rubros y localidades configurados."]
    left = places_requests_left(timezone.now())
    if left is not None:
        lines.append(f"📍 Quedan {left} requests de Places este mes.")
    try:
        if not costs.allow("google_places", 0):
            lines.append("⚠️ Places está apagado por presupuesto: la corrida no va a traer nada.")
    except Exception:
        log.exception("/buscar: no se pudo consultar el presupuesto")
    ctx.reply(
        "\n".join(lines),
        [[Button("✅ Sí, buscar", callback_data=CONFIRM), Button("✖️ Cancelar", callback_data=CANCEL)]],
    )


@router.callback(PREFIX)
def prospect_button(ctx: Context) -> None:
    if ctx.callback_data == CANCEL:
        ctx.answer("Cancelado")
        ctx.edit("Prospección cancelada.")
        return
    if ctx.callback_data != CONFIRM:
        ctx.answer("Acción no disponible")
        return
    try:
        result = current_app.send_task(PROSPECT_TASK)
    except Exception:
        log.exception("/buscar: no se pudo encolar %s", PROSPECT_TASK)
        ctx.answer("No pude arrancar la búsqueda")
        ctx.edit("⚠️ No pude encolar la prospección (¿está Redis/worker?). Mirá los logs.")
        return
    ctx.answer("Búsqueda en marcha")
    task_id = getattr(result, "id", "") or ""
    suffix = f"\n(tarea `{task_id}`)" if task_id else ""
    ctx.edit(
        "🔎 Prospección en marcha. Los leads nuevos se puntúan y aparecen en el próximo brief." + suffix
    )
