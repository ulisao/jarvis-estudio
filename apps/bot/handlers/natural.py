"""Lenguaje natural por texto (4.T2): un mensaje libre de Ulises se clasifica con Haiku.

- `recordatorio` / `idea` → `personal_writer.add_item` (Notion) y confirma.
- `nota_lead`  → busca el lead; 1 match crea la `Interaction` `nota`; varios → botones
  `nl:nota:<token>:<lead_id>` (la nota queda en caché bajo `<token>`) + `nl:cancel:<token>`.
- `pregunta`   → Haiku responde con `PersonalContext` + CRM.
- audio / nota de voz → "la voz está desactivada" (no se transcribe nada).

Solo llega acá lo del chat del owner (el router descarta el resto sin responder).
"""

from __future__ import annotations

import logging
import secrets

from django.core.cache import cache
from django.utils import timezone

from apps.bot import natural
from apps.bot.brief import escape_md as md
from apps.bot.router import Context, router
from apps.bot.text import clip
from core.contracts import registry
from core.contracts.ports import BudgetExceeded
from core.contracts.types import Button, ButtonRows, InteractionKind

log = logging.getLogger(__name__)

PREFIX = "nl:"
CANCEL = "nl:cancel"
PENDING_TTL = 60 * 60  # la nota que espera confirmación vive 1 hora
MAX_CHOICES = 8

VOICE_OFF = "🔇 La voz está desactivada por ahora. Escribime el mensaje como texto."
NO_BUDGET = "💸 Se agotó el presupuesto de IA del mes, así que no puedo interpretar mensajes. Usá los comandos (/help)."
LLM_FAIL = "⚠️ No pude interpretar el mensaje ahora. Probá de nuevo en un rato o usá los comandos (/help)."
UNKNOWN = (
    "🤔 No entendí qué querés que haga. Puedo anotar recordatorios e ideas, guardar notas de "
    "un lead o responder sobre tu agenda y leads. Comandos: /help"
)


def _key(token: str) -> str:
    return f"bot:nl:nota:{token}"


@router.message("voice")
def voice_disabled(ctx: Context) -> None:
    ctx.reply(VOICE_OFF)


router.message("audio")(voice_disabled)


@router.message("text")
def natural_text(ctx: Context) -> None:
    text = ctx.text.strip()
    if not text:
        return
    try:
        intent = natural.classify(text, timezone.now())
    except BudgetExceeded:
        ctx.reply(NO_BUDGET)
        return
    except natural.ClassifyError:
        log.warning("lenguaje natural: respuesta del LLM no interpretable")
        ctx.reply(UNKNOWN)
        return
    except Exception:
        log.exception("lenguaje natural: falló la clasificación")
        ctx.reply(LLM_FAIL)
        return

    handler = {
        "recordatorio": _add_item,
        "idea": _add_item,
        "nota_lead": _lead_note,
        "pregunta": _question,
    }.get(intent.intencion)
    if handler is None:
        ctx.reply(UNKNOWN)
        return
    handler(ctx, intent, text)


def _add_item(ctx: Context, intent: natural.Intent, text: str) -> None:
    base = natural.BASE_BY_INTENT[intent.intencion]
    title = clip(intent.titulo or text, natural.TITLE_MAX)
    fecha = natural.fecha_para_notion(intent.fecha)
    try:
        registry.get_personal_writer().add_item(base, title, fecha, None)
    except Exception as exc:
        log.exception("lenguaje natural: no se pudo crear el item en %s", base)
        ctx.reply(f"⚠️ No pude anotarlo en {md(base)}: {md(clip(str(exc), 200))}")
        return
    when = f" — {md(natural.fecha_texto(fecha))}" if fecha else ""
    icon = "💡" if intent.intencion == "idea" else "⏰"
    ctx.reply(f"{icon} Anotado en {md(base)}: «{md(title)}»{when}")


def _lead_note(ctx: Context, intent: natural.Intent, text: str) -> None:
    query = intent.lead
    note = clip(intent.texto or text, natural.NOTE_MAX)
    if not query:
        ctx.reply("¿De qué lead es la nota? Decime el nombre, o usá /nota <id> <texto>.")
        return
    try:
        leads = registry.get_lead_repository().search(query)
    except Exception:
        log.exception("lenguaje natural: falló la búsqueda de leads")
        ctx.reply("⚠️ No pude buscar el lead ahora. Probá con /nota <id> <texto>.")
        return
    if not leads:
        ctx.reply(f"No encontré leads con «{md(clip(query, 100))}». Buscalo con /lead <nombre>.")
        return
    if len(leads) == 1:
        ctx.reply(_save_note(leads[0].id, note))
        return
    token = secrets.token_hex(4)
    cache.set(_key(token), note, PENDING_TTL)
    buttons: ButtonRows = []
    for lead in leads[:MAX_CHOICES]:
        extra = f" ({lead.localidad})" if lead.localidad else ""
        label = clip(f"{lead.nombre}{extra} · #{lead.id}", 60)
        buttons.append([Button(label, callback_data=f"{PREFIX}nota:{token}:{lead.id}")])
    buttons.append([Button("✖️ Cancelar", callback_data=f"{CANCEL}:{token}")])
    ctx.reply(
        f"Encontré {len(leads)} leads con «{md(clip(query, 100))}». ¿En cuál guardo la nota?\n"
        f"«{md(clip(note, 200))}»",
        buttons,
    )


def _save_note(lead_id: int, note: str) -> str:
    repo = registry.get_lead_repository()
    try:
        repo.add_interaction(lead_id, InteractionKind.NOTA, note, origen="telegram")
        lead = repo.get(lead_id)
    except Exception:
        log.exception("lenguaje natural: no se pudo guardar la nota en #%s", lead_id)
        return f"⚠️ No pude guardar la nota en el lead #{lead_id}."
    name = md(lead.nombre) if lead else f"#{lead_id}"
    return f"📝 Nota guardada en {name} (#{lead_id})."


def _question(ctx: Context, intent: natural.Intent, text: str) -> None:
    try:
        answer = natural.answer_question(text, intent.lead)
    except BudgetExceeded:
        ctx.reply(NO_BUDGET)
        return
    except Exception:
        log.exception("lenguaje natural: falló la respuesta")
        ctx.reply(LLM_FAIL)
        return
    ctx.reply(md(answer))


@router.callback(PREFIX)
def note_button(ctx: Context) -> None:
    if ctx.callback_data.startswith(CANCEL):
        token = ctx.callback_data.partition(CANCEL + ":")[2]
        if token:
            cache.delete(_key(token))
        ctx.answer("Cancelado")
        ctx.edit("Nota cancelada.")
        return
    parts = ctx.callback_data.split(":")
    if len(parts) != 4 or parts[1] != "nota" or not parts[3].isdigit():
        ctx.answer("Botón inválido")
        return
    token, lead_id = parts[2], int(parts[3])
    note = cache.get(_key(token))
    if note is None:
        ctx.answer("Ya no está disponible")
        return
    cache.delete(_key(token))  # un solo uso: el doble tap no duplica la nota
    ctx.answer("Guardando…")
    ctx.edit(_save_note(lead_id, note))
