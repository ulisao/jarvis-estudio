"""/ig (5.T1; leads-ig): el Instagram de un lead.

    /ig <lead>              lo busca solo: encola por nombre `apps.leads.tasks.enriquecer_instagram`
                            (`send_task`, sin importar `apps.leads`), que lo valida contra el lead,
                            guarda bio y fotos y le avisa a Ulises.
    /ig <lead> @usuario     lo carga a mano (queda confirmado). Con la Fábrica prendida, además
                            analiza su estética como siempre (`apps.bot.tasks.analyze_instagram`);
                            apagada, la tarea de leads baja su perfil y sus fotos.

<lead> = id (12, #12) o texto de búsqueda; el usuario puede ser @usuario o la URL de instagram.com
(último token). Ya no depende de la Fábrica: es parte de los leads.

Botones (prefijo `ig:`): `ig:auto:<lead_id>` y `ig:pick:<lead_id>:<usuario>` para elegir entre varios
leads (encolan directo, es el único paso), `ig:no` cancelar. Un lock evita cobrar dos veces por
doble toque.
"""

from __future__ import annotations

import logging

from celery import current_app
from django.core.cache import cache

from apps.bot import ig_text as it
from apps.bot.router import Context, fabrica_activa, router
from apps.bot.text import clip
from core.contracts import registry
from core.contracts.ports import InvalidInstagramUsername
from core.contracts.types import Button, ButtonRows, Lead

log = logging.getLogger(__name__)

MAX_CHOICES = 8
LOCK_TIMEOUT = 15 * 60  # segundos (análisis de la Fábrica)
DEDUPE_S = 60  # doble toque; mientras corre, la tarea de leads tiene su propio lock por lead
ENRIQUECER_TASK = "apps.leads.tasks.enriquecer_instagram"
md = it.md


def _lookup_id(raw: str) -> int | None:
    raw = raw.strip().lstrip("#")
    return int(raw) if raw.isdigit() and int(raw) > 0 else None


def _say(ctx: Context, edit: bool, text: str) -> None:
    if edit:
        ctx.edit(text)
    else:
        ctx.reply(text)


def _start(ctx: Context, lead: Lead, user: str | None, edit: bool) -> None:
    """`user` None = búsqueda automática. `edit`: viene de un botón (edita el mensaje)."""
    if user is not None and fabrica_activa():
        _start_fabrica(ctx, lead, user, edit)
    else:
        _encolar_leads(ctx, lead, user, edit)


def _encolar_leads(ctx: Context, lead: Lead, user: str | None, edit: bool) -> None:
    key = it.auto_lock_key(lead.id) if user is None else it.lock_key(lead.id, user)
    if not cache.add(key, 1, DEDUPE_S):
        if edit:
            ctx.answer("Ya lo estoy buscando")
        else:
            ctx.reply(f"Ya lo estoy buscando para {md(lead.nombre)}: te aviso cuando esté.")
        return
    kwargs = {"forzar": True, "avisar": True} if user is None else {"usuario": user, "forzar": True, "avisar": True}
    try:
        current_app.send_task(ENRIQUECER_TASK, args=[lead.id], kwargs=kwargs)
    except Exception:
        log.exception("/ig: no se pudo encolar %s", ENRIQUECER_TASK)
        cache.delete(key)
        if edit:
            ctx.answer("No pude empezar")
        _say(ctx, edit, it.ENCOLAR_FALLO)
        return
    text = it.auto_working_text(lead.nombre) if user is None else it.manual_working_text(user, lead.nombre)
    if edit:
        ctx.answer("Buscando…")
        try:
            ctx.edit(text)  # sin botones: no se dispara dos veces
        except Exception:
            log.exception("/ig: no se pudo editar el mensaje de selección")
    else:
        ctx.reply(text)


def _start_fabrica(ctx: Context, lead: Lead, user: str, edit: bool) -> None:
    """Fábrica prendida: guarda el usuario, avisa y encola el análisis de estética."""
    key = it.lock_key(lead.id, user)
    if not cache.add(key, 1, LOCK_TIMEOUT):
        if edit:
            ctx.answer("Ya lo estoy analizando")
        else:
            ctx.reply(f"Ya estoy analizando @{md(user)} para {md(lead.nombre)}.")
        return
    try:
        registry.get_lead_repository().set_instagram(lead.id, user)
    except Exception:
        log.exception("/ig: no se pudo guardar el Instagram del lead %s", lead.id)
        cache.delete(key)
        _say(ctx, edit, "⚠️ No pude guardar el usuario en el lead (mirá los logs). No se gastó nada.")
        return
    text = it.working_text(user, lead.nombre)
    if edit:
        ctx.answer("Analizando…")
        try:
            ctx.edit(text)  # sin botones: no se dispara dos veces
        except Exception:
            log.exception("/ig: no se pudo editar el mensaje de selección")
    else:
        ctx.reply(text)
    from apps.bot.tasks import analyze_instagram

    try:
        analyze_instagram.delay(lead.id, user, ctx.incoming.message_id)
    except Exception:
        log.exception("/ig: no se pudo encolar analyze_instagram")
        cache.delete(key)
        ctx.reply("⚠️ No pude encolar el análisis (¿está Redis/worker?). El usuario quedó guardado; probá de nuevo.")


def _boton(lead: Lead, user: str | None) -> list[Button]:
    extra = f" ({lead.localidad})" if lead.localidad else ""
    data = it.cb_auto(lead.id) if user is None else it.cb("pick", lead.id, user)
    return [Button(clip(f"{lead.nombre}{extra} · #{lead.id}", 60), callback_data=data)]


@router.command("ig", "Instagram de un lead: /ig <lead> [@usuario]")
def ig(ctx: Context) -> None:
    parsed = it.parse_args(ctx.args)
    if parsed is None:
        ctx.reply(it.USAGE)
        return
    query, raw_user = parsed
    user = None
    if raw_user is not None:
        try:
            user = it.username(raw_user)
        except InvalidInstagramUsername:
            ctx.reply(it.bad_username_text(raw_user))
            return
    repo = registry.get_lead_repository()
    lead_id = _lookup_id(query)
    if lead_id is not None:
        lead = repo.get(lead_id)
        if lead is None:
            ctx.reply(f"No existe el lead #{lead_id}. Buscalo con /lead <nombre>.")
            return
        _start(ctx, lead, user, edit=False)
        return
    results = repo.search(query)
    if not results:
        ctx.reply(f"No encontré leads con «{md(clip(query, 100))}». Probá con /lead <nombre>.")
        return
    if len(results) == 1:
        _start(ctx, results[0], user, edit=False)
        return
    shown = results[:MAX_CHOICES]
    pregunta = f"¿De cuál es @{md(user)}?" if user else "¿De cuál busco el Instagram?"
    lines = [f"Encontré {len(results)} leads con «{md(clip(query, 100))}». {pregunta}"]
    if len(results) > len(shown):
        lines.append(f"(muestro {len(shown)}; afiná la búsqueda para ver el resto)")
    buttons: ButtonRows = [_boton(lead, user) for lead in shown]
    buttons.append([Button("✖️ Cancelar", callback_data=it.CANCEL)])
    ctx.reply("\n".join(lines), buttons)


@router.callback(it.PREFIX)
def ig_button(ctx: Context) -> None:
    if ctx.callback_data == it.CANCEL:
        ctx.answer("Cancelado")
        ctx.edit("Listo, cancelado. No se gastó nada.")
        return
    parsed = it.parse_cb(ctx.callback_data)
    if parsed is None:
        ctx.answer("Botón inválido")
        return
    _, lead_id, user = parsed
    lead = registry.get_lead_repository().get(lead_id)
    if lead is None:
        ctx.answer("Ese lead ya no existe")
        return
    _start(ctx, lead, user, edit=True)
