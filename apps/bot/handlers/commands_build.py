"""/armar (3.T1): arma un borrador de la Fábrica para un lead, con confirmación de costo.

    /armar landing|bot|recepcionista <lead>     <lead> = id (12, #12) o texto de búsqueda

Botones (prefijo `armar:`):

- `armar:pick:<kind>:<id>`  elegir entre varios leads encontrados → confirmación (edita)
- `armar:ask:<kind>:<id>`   desde la ficha de /lead → confirmación (mensaje nuevo)
- `armar:ok:<kind>:<id>`    confirmar: edita a "⏳ Armando…" sin botones y encola
                            `apps.bot.tasks.build_and_report`
- `armar:no`                cancelar

El build lo hace el `service_builder` del registry (nunca se importa `apps.factory`).
El resultado es solo para Ulises: no se manda nada al cliente.
"""

from __future__ import annotations

import logging

from django.core.cache import cache

from apps.bot import build_text as bt
from apps.bot.router import Context, fabrica_activa, router
from apps.bot.text import clip
from core.contracts import registry
from core.contracts.types import Button, ButtonRows, Lead, ServiceKind

log = logging.getLogger(__name__)

MAX_CHOICES = 8
LOCK_TIMEOUT = 15 * 60  # segundos: evita dos builds por doble tap del mismo mensaje

md = bt.md

USAGE = (
    "Uso: /armar landing|bot|recepcionista <lead>\n"
    "<lead> es el id (12 o #12) o parte del nombre. Ej.: /armar landing Ferretería López"
)


def _confirmation(kind: ServiceKind, lead: Lead) -> tuple[str, ButtonRows | None]:
    try:
        est = registry.get_service_builder().estimate_usd(kind)
        mode = bt.budget_mode(est)
    except Exception:
        log.exception("/armar: no se pudo estimar el costo de %s", kind)
        return "⚠️ No pude estimar el costo ahora (mirá los logs). Probá de nuevo en un rato.", None
    return bt.confirm_view(kind, lead, est, mode)


def _lookup_id(raw: str) -> int | None:
    raw = raw.strip().lstrip("#")
    return int(raw) if raw.isdigit() and int(raw) > 0 else None


@router.command("armar", "Armar un borrador: /armar landing|bot|recepcionista <lead>", enabled=fabrica_activa)
def armar(ctx: Context) -> None:
    word, _, query = ctx.args.strip().partition(" ")
    query = query.strip()
    if not word:
        ctx.reply(USAGE)
        return
    kind = bt.parse_kind(word)
    if kind is None:
        ctx.reply(f"No sé armar «{md(clip(word, 30))}». Opciones: landing, bot, recepcionista.\n\n{USAGE}")
        return
    if not query:
        ctx.reply(USAGE)
        return
    repo = registry.get_lead_repository()
    lead_id = _lookup_id(query)
    if lead_id is not None:
        lead = repo.get(lead_id)
        if lead is None:
            ctx.reply(f"No existe el lead #{lead_id}. Buscalo con /lead <nombre>.")
            return
        ctx.reply(*_confirmation(kind, lead))
        return
    results = repo.search(query)
    if not results:
        ctx.reply(f"No encontré leads con «{md(clip(query, 100))}». Probá con /lead <nombre>.")
        return
    if len(results) == 1:
        ctx.reply(*_confirmation(kind, results[0]))
        return
    shown = results[:MAX_CHOICES]
    lines = [f"Encontré {len(results)} leads con «{md(clip(query, 100))}». ¿Para cuál armo la {md(bt.label(kind).lower())}?"]
    if len(results) > len(shown):
        lines.append(f"(muestro {len(shown)}; afiná la búsqueda para ver el resto)")
    buttons: ButtonRows = []
    for lead in shown:
        extra = f" ({lead.localidad})" if lead.localidad else ""
        buttons.append([Button(clip(f"{lead.nombre}{extra} · #{lead.id}", 60), callback_data=bt.cb("pick", kind, lead.id))])
    buttons.append([Button("✖️ Cancelar", callback_data=bt.CANCEL)])
    ctx.reply("\n".join(lines), buttons)


def _lock_key(ctx: Context, kind: ServiceKind, lead_id: int) -> str:
    msg = ctx.incoming.message_id
    return f"bot:armar:lock:{msg}" if msg is not None else f"bot:armar:lock:{kind.value}:{lead_id}"


@router.callback(bt.PREFIX, enabled=fabrica_activa)
def armar_button(ctx: Context) -> None:
    if ctx.callback_data == bt.CANCEL:
        ctx.answer("Cancelado")
        ctx.edit("Armado cancelado. No se gastó nada.")
        return
    parsed = bt.parse_cb(ctx.callback_data)
    if parsed is None:
        ctx.answer("Botón inválido")
        return
    action, kind, lead_id = parsed
    lead = registry.get_lead_repository().get(lead_id)
    if lead is None:
        ctx.answer("Ese lead ya no existe")
        return

    if action in ("pick", "ask"):
        ctx.answer()
        text, buttons = _confirmation(kind, lead)
        if action == "pick":
            ctx.edit(text, buttons)
        else:  # desde la ficha: no pisar la ficha
            ctx.reply(text, buttons)
        return

    # action == "ok"
    key = _lock_key(ctx, kind, lead_id)
    if not cache.add(key, 1, LOCK_TIMEOUT):
        ctx.answer("Ya lo estoy armando")
        return
    ctx.answer("Armando…")
    try:
        ctx.edit(bt.working_text(kind, lead.nombre))  # sin botones: no se dispara dos veces
    except Exception:
        log.exception("/armar: no se pudo editar el mensaje de confirmación")
    from apps.bot.tasks import build_and_report

    try:
        build_and_report.delay(kind.value, lead_id, ctx.incoming.message_id)
    except Exception:
        log.exception("/armar: no se pudo encolar build_and_report")
        cache.delete(key)
        ctx.edit("⚠️ No pude encolar el armado (¿está Redis/worker?). Mirá los logs y probá de nuevo.")
