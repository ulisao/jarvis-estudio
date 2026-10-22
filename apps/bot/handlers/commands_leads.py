"""Comandos de leads (1.T3): /pendientes, /lead <texto>, /nota <lead_id> <texto>.

Botones propios con prefijo `ficha:` (el prefijo `lead:` es del brief, 1.T2):

- `ficha:<id>`            muestra la ficha del lead (desde la lista de /lead)
- `ficha:<id>:<acción>`   contactar | descartar | mastarde desde la ficha; cambia el
                          estado (misma lógica que el brief) y re-renderiza la ficha
"""

from __future__ import annotations

import logging

from django.utils import timezone

from apps.bot import brief, build_text
from apps.bot.handlers.leads import apply_action
from apps.bot.router import Context, fabrica_activa, router
from apps.bot.text import clip, join_blocks, local_dt
from core.contracts import registry
from core.contracts.ports import LeadNotFound
from core.contracts.types import Button, ButtonRows, Interaction, InteractionKind, Lead, LeadStatus

log = logging.getLogger(__name__)

FICHA_PREFIX = "ficha:"
MAX_CHOICES = 8  # botones en la lista de /lead con varios resultados
HISTORY_SIZE = 5  # últimas interacciones en la ficha
NOTE_MAX = 2000

md = brief.escape_md

STATUS_LABELS: dict[LeadStatus, str] = {
    LeadStatus.NUEVO: "🆕 Nuevo",
    LeadStatus.SUGERIDO: "💡 Sugerido",
    LeadStatus.CONTACTAR: "✅ Para contactar",
    LeadStatus.CONTACTADO: "📨 Contactado",
    LeadStatus.REUNION: "🤝 Reunión",
    LeadStatus.CLIENTE: "⭐ Cliente",
    LeadStatus.DESCARTADO: "❌ Descartado",
    LeadStatus.MAS_TARDE: "⏰ Más tarde",
}
KIND_LABELS: dict[InteractionKind, str] = {
    InteractionKind.NOTA: "📝",
    InteractionKind.LLAMADA: "📞",
    InteractionKind.CALLBACK: "🔁",
    InteractionKind.CONTACTO: "💬",
    InteractionKind.ESTADO: "🔄",
}


def ficha_data(lead_id: int, action: str | None = None) -> str:
    return f"{FICHA_PREFIX}{lead_id}" + (f":{action}" if action else "")


def parse_ficha(data: str) -> tuple[int, str | None] | None:
    """`"ficha:12"` -> `(12, None)`; `"ficha:12:contactar"` -> `(12, "contactar")`."""
    if not data.startswith(FICHA_PREFIX):
        return None
    parts = data[len(FICHA_PREFIX):].split(":")
    if len(parts) not in (1, 2):
        return None
    try:
        lead_id = int(parts[0])
    except ValueError:
        return None
    return lead_id, (parts[1] if len(parts) == 2 else None)


def score_text(lead: Lead) -> str:
    return f"*{lead.score}*/100" if lead.score is not None else "sin score"


def web_check_summary(lead: Lead) -> str:
    """Resumen de una línea del `web_check` de 1.D3 (claves conocidas; el resto se ignora)."""
    check = lead.web_check or {}
    if not check:
        return "sin chequear" if lead.web else "sin web"
    if check.get("exists") is False:
        return "no tiene web"
    parts: list[str] = []
    status = check.get("status")
    if status is not None:
        parts.append("responde OK" if status == 200 else f"HTTP {status}")
    if "error" in check and check["error"]:
        parts.append(f"error: {str(check['error'])[:60]}")
    for key, label in (("https", "HTTPS"), ("viewport", "mobile"), ("whatsapp_link", "WhatsApp")):
        if key in check:
            parts.append(f"{label} {'✓' if check[key] else '✗'}")
    return ", ".join(parts) or "chequeada"


def interaction_line(inter: Interaction) -> str:
    icon = KIND_LABELS.get(inter.kind, "•")
    return f"{icon} {local_dt(inter.created_at)} — {md(clip(inter.text, 300))}"


def render_ficha(lead: Lead, interactions: list[Interaction]) -> tuple[str, ButtonRows]:
    lines = [f"🏪 *{md(lead.nombre)}* · {score_text(lead)} · #{lead.id}"]
    status = STATUS_LABELS.get(lead.status, lead.status.value)
    if lead.next_action_at:
        status += f" (📅 {local_dt(lead.next_action_at)})"
    lines.append(f"Estado: {status}")
    place = " · ".join(md(x) for x in (lead.rubro, lead.localidad) if x)
    if place:
        lines.append(place)
    if lead.motivo:
        lines.append(f"💡 {md(lead.motivo)}")
    if lead.servicio_sugerido:
        lines.append(f"🛠 Servicio: {brief.SERVICE_LABELS.get(lead.servicio_sugerido, str(lead.servicio_sugerido))}")
    if lead.direccion:
        lines.append(f"🏠 {md(lead.direccion)}")
    if lead.telefono:
        lines.append(f"📞 {md(lead.telefono)}")
    if lead.rating is not None:
        reviews = f" ({lead.user_rating_count} reseñas)" if lead.user_rating_count is not None else ""
        lines.append(f"⭐ {lead.rating}{reviews}")
    lines.append(f"🌐 {md(lead.web) + ' — ' if lead.web else ''}{web_check_summary(lead)}")
    if lead.maps_url:
        lines.append(f"📍 [Ver en Maps]({lead.maps_url})")

    head = "\n".join(lines)
    recent = interactions[-HISTORY_SIZE:]
    if recent:
        title = f"*Historial* (últimas {len(recent)} de {len(interactions)}):" if len(interactions) > len(recent) else "*Historial:*"
        text = join_blocks(head + "\n\n" + title, [interaction_line(i) for i in recent], sep="\n")
    else:
        text = clip(head + "\n\nSin historial todavía. Agregá una nota con /nota " + str(lead.id) + " <texto>")
    buttons: ButtonRows = [
        [
            Button("✅ Contactar", callback_data=ficha_data(lead.id, "contactar")),
            Button("❌ Descartar", callback_data=ficha_data(lead.id, "descartar")),
            Button("⏰ En 7 días", callback_data=ficha_data(lead.id, "mastarde")),
        ]
    ]
    if fabrica_activa() and lead.servicio_sugerido in build_text.BUILDABLE:  # 3.T1: lleva a la confirmación de /armar
        buttons.append(
            [Button(f"🛠 Armar {build_text.label(lead.servicio_sugerido).lower()}",
                    callback_data=build_text.cb("ask", lead.servicio_sugerido, lead.id))]
        )
    return text, buttons


def _send_ficha(ctx: Context, lead: Lead) -> None:
    repo = registry.get_lead_repository()
    text, buttons = render_ficha(lead, repo.interactions(lead.id))
    ctx.reply(text, buttons)


# --- /pendientes ------------------------------------------------------------------


def pendiente_block(n: int, lead: Lead) -> str:
    lines = [f"*{n}.* {md(lead.nombre)} · {score_text(lead)} · #{lead.id}"]
    if lead.next_action_at:
        lines.append(f"📅 {local_dt(lead.next_action_at)}")
    elif lead.updated_at:
        lines.append(f"📅 sin fecha (marcado el {local_dt(lead.updated_at, '%d/%m')})")
    else:
        lines.append("📅 sin fecha")
    lines.append(f"📞 {md(lead.telefono)}" if lead.telefono else "📞 sin teléfono")
    if lead.maps_url:
        lines.append(f"📍 [Ver en Maps]({lead.maps_url})")
    return "\n".join(lines)


@router.command("pendientes", "Leads para contactar")
def pendientes(ctx: Context) -> None:
    leads = registry.get_lead_repository().list_by_status(LeadStatus.CONTACTAR)
    if not leads:
        ctx.reply("No tenés leads para contactar 🎉\nCuando toques ✅ Contactar en el brief aparecen acá.")
        return
    head = f"📋 *Para contactar* ({len(leads)}):"
    blocks = [pendiente_block(n, lead) for n, lead in enumerate(leads, start=1)]
    ctx.reply(join_blocks(head, blocks))


# --- /lead ------------------------------------------------------------------------


@router.command("lead", "Buscar un lead por nombre: /lead <texto>")
def lead_cmd(ctx: Context) -> None:
    query = ctx.args.strip()
    if not query:
        ctx.reply("Uso: /lead <nombre o parte del nombre> (o /lead <id>)")
        return
    repo = registry.get_lead_repository()
    if query.isdigit():
        lead = repo.get(int(query))
        if lead is not None:
            _send_ficha(ctx, lead)
            return
    results = repo.search(query)
    if not results:
        ctx.reply(f"No encontré leads con «{md(clip(query, 100))}».")
        return
    if len(results) == 1:
        _send_ficha(ctx, results[0])
        return
    shown = results[:MAX_CHOICES]
    lines = [f"Encontré {len(results)} leads con «{md(clip(query, 100))}». Elegí uno:"]
    if len(results) > len(shown):
        lines.append(f"(muestro los {len(shown)} de mayor score; afiná la búsqueda para ver el resto)")
    buttons: ButtonRows = []
    for lead in shown:
        score = f" · {lead.score}" if lead.score is not None else ""
        extra = f" ({lead.localidad})" if lead.localidad else ""
        buttons.append([Button(clip(f"{lead.nombre}{extra}{score}", 60), callback_data=ficha_data(lead.id))])
    ctx.reply("\n".join(lines), buttons)


@router.callback(FICHA_PREFIX)
def ficha_button(ctx: Context) -> None:
    parsed = parse_ficha(ctx.callback_data)
    if parsed is None:
        ctx.answer("Botón inválido")
        return
    lead_id, action = parsed
    repo = registry.get_lead_repository()

    if action is None:
        lead = repo.get(lead_id)
        if lead is None:
            ctx.answer("Ese lead ya no existe")
            return
        ctx.answer()
        _send_ficha(ctx, lead)
        return

    status = brief.ACTIONS.get(action)
    if status is None:
        ctx.answer("Acción no disponible")
        return
    try:
        lead = apply_action(repo, lead_id, status, timezone.now(), origen="ficha")
    except LeadNotFound:
        ctx.answer("Ese lead ya no existe")
        return
    ctx.answer(f"{lead.nombre[:150]}: {brief.status_label(lead)}")
    try:
        text, buttons = render_ficha(lead, repo.interactions(lead_id))
        ctx.edit(text, buttons)
    except Exception:  # editar es cosmético: el estado ya cambió
        log.exception("no se pudo editar la ficha del lead %s", lead_id)


# --- /nota ------------------------------------------------------------------------


@router.command("nota", "Agregar una nota a un lead: /nota <id> <texto>")
def nota(ctx: Context) -> None:
    raw_id, _, text = ctx.args.strip().partition(" ")
    text = text.strip()
    if not raw_id or not text:
        ctx.reply("Uso: /nota <id del lead> <texto>\nEl id aparece en /pendientes y en /lead.")
        return
    try:
        lead_id = int(raw_id.lstrip("#"))
    except ValueError:
        ctx.reply(f"«{md(clip(raw_id, 30))}» no es un id válido. Uso: /nota <id> <texto>")
        return
    if lead_id <= 0:
        ctx.reply("El id tiene que ser un número positivo.")
        return
    repo = registry.get_lead_repository()
    try:
        repo.add_interaction(lead_id, InteractionKind.NOTA, clip(text, NOTE_MAX), origen="telegram")
    except LeadNotFound:
        ctx.reply(f"No existe el lead #{lead_id}. Buscalo con /lead <nombre>.")
        return
    lead = repo.get(lead_id)
    name = md(lead.nombre) if lead else f"#{lead_id}"
    ctx.reply(f"📝 Nota guardada en {name} (#{lead_id}).")
