"""/buscar ahora (1.T3): dispara la prospección semanal a mano, con confirmación.

La tarea es de 1.D4 (`apps/leads`); se encola **por nombre** con `send_task`, sin
importar `apps.leads`. Botones: `prospect:confirm` / `prospect:cancel`.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from celery import current_app
from django.apps import apps as django_apps
from django.conf import settings
from django.utils import timezone

from apps.bot.brief import format_usd
from apps.bot.handlers.commands_costs import places_requests_left
from apps.bot.router import Context, router
from core import costs
from core.contracts.types import Button

log = logging.getLogger(__name__)

PROSPECT_TASK = "apps.leads.tasks.prospect_weekly"
PREFIX = "prospect:"
CONFIRM = "prospect:confirm"
CANCEL = "prospect:cancel"
# Precio de `apps.leads.maps_apify.estimate_usd` (un test los mantiene iguales; el bot no importa apps.leads).
APIFY_START_USD = Decimal("0.007")
APIFY_PLACE_USD = Decimal("0.005")


def _apify_lines() -> list[str]:
    """Lo que cuesta la corrida en Apify (peor caso) y cuánto queda de su tope propio."""
    targets = django_apps.get_model("leads", "SearchTarget").objects.filter(activo=True).count()
    tope_busqueda = int(getattr(settings, "APIFY_MAPS_MAX_PER_SEARCH", 5))
    estimado = APIFY_START_USD + targets * tope_busqueda * APIFY_PLACE_USD
    lines = [
        f"💵 Cuesta hasta USD {format_usd(estimado)} ({targets} búsquedas × {tope_busqueda} lugares) y "
        "sale del tope de Apify"
    ]
    cap = costs.provider_cap("apify")
    if cap is not None:
        gastado = costs.month_by_provider()["apify"]
        lines[0] += f" (este mes: USD {format_usd(gastado)} de {format_usd(cap)})."
    if not costs.allow("apify", estimado):
        lines.append("⚠️ Apify está apagado por presupuesto: la corrida no va a arrancar.")
    return lines


@router.command("buscar", "Buscar leads nuevos ya: /buscar ahora")
def buscar(ctx: Context) -> None:
    if ctx.args.strip().lower() != "ahora":
        ctx.reply("Uso: /buscar ahora — corre la prospección semanal ya (pide confirmación).")
        return
    apify = getattr(settings, "LEADS_SOURCE", "apify") == "apify"
    fuente = "Google Maps (Apify)" if apify else "Google Places"
    lines = [f"🔎 ¿Corro la prospección ahora? Busca en {fuente} con todos los rubros y localidades configurados."]
    try:
        if apify:
            lines += _apify_lines()
        else:
            left = places_requests_left(timezone.now())
            if left is not None:
                lines.append(f"📍 Quedan {left} requests de Places este mes.")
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
