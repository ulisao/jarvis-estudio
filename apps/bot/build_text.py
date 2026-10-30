"""Textos de /armar (3.T1): confirmación de costo y resultado del build.

Lo usan `handlers/commands_build.py` (confirmación) y `tasks.build_and_report`
(resultado). Nada de esto se manda al cliente: es solo para Ulises.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from django.conf import settings

from core import costs
from core.contracts.types import Button, ButtonRows, Deliverable, Lead, ServiceKind

from .brief import SERVICE_LABELS, escape_md, format_usd
from .text import clip, join_blocks

log = logging.getLogger(__name__)

md = escape_md

PREFIX = "armar:"
CANCEL = "armar:no"

# Palabras aceptadas en `/armar <kind> <lead>` (en minúsculas).
KIND_ALIASES: dict[str, ServiceKind] = {
    "landing": ServiceKind.LANDING,
    "web": ServiceKind.LANDING,
    "bot": ServiceKind.BOT_WHATSAPP,
    "bot_whatsapp": ServiceKind.BOT_WHATSAPP,
    "whatsapp": ServiceKind.BOT_WHATSAPP,
    "recepcionista": ServiceKind.RECEPCIONISTA,
}
BUILDABLE = (ServiceKind.LANDING, ServiceKind.BOT_WHATSAPP, ServiceKind.RECEPCIONISTA)

# Modos de presupuesto para la confirmación
SONNET, HAIKU, NONE = "sonnet", "haiku", "none"


def parse_kind(word: str) -> ServiceKind | None:
    return KIND_ALIASES.get((word or "").strip().lower())


def label(kind: ServiceKind) -> str:
    return SERVICE_LABELS.get(kind, str(kind))


def cb(action: str, kind: ServiceKind, lead_id: int) -> str:
    """`armar:<action>:<kind>:<lead_id>` (action: pick | ask | ok)."""
    return f"{PREFIX}{action}:{ServiceKind(kind).value}:{lead_id}"


def parse_cb(data: str) -> tuple[str, ServiceKind, int] | None:
    parts = data.split(":")
    if len(parts) != 4 or parts[0] != "armar" or parts[1] not in ("pick", "ask", "ok"):
        return None
    try:
        kind = ServiceKind(parts[2])
        lead_id = int(parts[3])
    except ValueError:
        return None
    if kind not in BUILDABLE or lead_id <= 0:
        return None
    return parts[1], kind, lead_id


def budget_mode(est: Decimal) -> str:
    """Qué modelo va a poder usar el build: sonnet, haiku (económico) o none."""
    if costs.allow("anthropic:sonnet", est):
        return SONNET
    if costs.allow("anthropic:haiku", est):
        return HAIKU
    return NONE


def spent_line() -> str:
    budget = format_usd(Decimal(str(settings.MONTHLY_BUDGET_USD)))
    try:
        return f"gasto del mes USD {format_usd(costs.month_total_general())} de {budget}"
    except Exception:
        log.exception("/armar: no se pudo calcular el gasto del mes")
        return f"gasto del mes no disponible (presupuesto USD {budget})"


def confirm_view(kind: ServiceKind, lead: Lead, est: Decimal, mode: str) -> tuple[str, ButtonRows | None]:
    """Texto + botones de la confirmación. Sin botón de armar si no hay presupuesto."""
    head = (
        f"🛠 Armar *{md(label(kind))}* para *{md(lead.nombre)}* (#{lead.id}) · "
        f"costo estimado USD {format_usd(est)} (hasta el doble si reintenta) · {spent_line()}"
    )
    if mode == NONE:
        return (
            head + "\n\n⛔ No hay presupuesto ni para el modelo económico (Haiku) este mes: no puedo armarlo.",
            None,
        )
    lines = [head]
    if mode == HAIKU:
        lines.append(
            "⚠️ Sonnet está cortado por presupuesto: se va a usar el modelo económico (Haiku); "
            "el texto va a necesitar más revisión."
        )
    lines.append("Queda como borrador solo para vos: no se manda nada al cliente.")
    buttons: ButtonRows = [
        [Button("✅ Sí, armar", callback_data=cb("ok", kind, lead.id)), Button("✖️ Cancelar", callback_data=CANCEL)]
    ]
    return "\n\n".join(lines), buttons


def working_text(kind: ServiceKind, lead_name: str) -> str:
    return f"⏳ Armando *{md(label(kind))}* para *{md(lead_name)}*… Te aviso cuando esté (tarda unos minutos)."


_CAMPOS_LEGIBLES = {"whatsapp": "WhatsApp", "direccion": "dirección", "horarios": "horarios"}


def _modo_line(d: Deliverable) -> str | None:
    """Una línea con el modo de la landing: a medida (HTML) o plantilla de respaldo."""
    if d.kind != ServiceKind.LANDING:
        return None
    if (d.content or {}).get("modo") == "html":
        return "🎨 Landing a medida"
    nota = (d.nota or "").strip()
    if nota:
        motivo = clip(nota.splitlines()[0].strip(), 200)
        return f"🧩 Se armó con la plantilla (la versión a medida falló: {md(motivo)})"
    return None


def result_text(d: Deliverable, lead_name: str) -> str:
    """Mensaje final del build (recortado a 4096)."""
    kind = ServiceKind(d.kind)
    head = [f"✅ Borrador de *{md(label(kind))}* para *{md(lead_name)}* (#{d.lead_id}) listo · borrador #{d.id}"]
    if d.error:
        head.append(f"⚠️ Sin preview: {md(clip(d.error, 800))}")
    elif d.preview_url:
        head.append(f"🔗 Preview: {md(d.preview_url)}")
    if d.modelo_economico:
        head.append("⚠️ Generado con modelo económico (Haiku): revisá bien el texto.")
    if kind != ServiceKind.LANDING and d.build_path:
        head.append(
            f"📦 El JSON quedó en el servidor: {md(d.build_path)} (bajalo desde el admin, borrador #{d.id})."
        )
    modo = _modo_line(d)
    if modo:
        head.append(modo)
    footer = "🔒 No se mandó nada al cliente. Revisalo antes de mandarlo."
    campos = list(d.campos_completar or [])
    if (d.content or {}).get("modo") == "html" and d.kind == ServiceKind.LANDING:
        if campos:
            legibles = ", ".join(_CAMPOS_LEGIBLES.get(c, c) for c in campos)
            head.append(f"✏️ Datos que faltan para completarla: {md(legibles)}")
        body = "\n\n".join(head)
    elif campos:
        title = "\n\n".join(head) + f"\n\n✏️ *Campos \\[COMPLETAR]* ({len(campos)}):"
        body = join_blocks(title, [f"• {md(c)}" for c in campos], sep="\n", limit=4096 - len(footer) - 2)
    else:
        body = "\n\n".join(head) + "\n\n✏️ Sin campos \\[COMPLETAR]."
    return clip(body + "\n\n" + footer)


def error_text(kind: ServiceKind, lead_id: int, lead_name: str, exc: BaseException) -> str:
    from core.contracts.ports import BudgetExceeded, LeadNotFound

    who = f"*{md(lead_name)}* (#{lead_id})" if lead_name else f"#{lead_id}"
    what = f"*{md(label(kind))}* para {who}"
    if isinstance(exc, LeadNotFound):
        return f"⚠️ No pude armar {what}: el lead ya no existe."
    if isinstance(exc, BudgetExceeded):
        return f"⛔ No pude armar {what}: no queda presupuesto de IA este mes. Mirá /gasto."
    if isinstance(exc, ValueError):
        return f"⚠️ No pude armar {what}: {md(clip(str(exc), 300))}"
    return f"⚠️ Falló el armado de {what} (error inesperado, mirá los logs). No se mandó nada al cliente."
