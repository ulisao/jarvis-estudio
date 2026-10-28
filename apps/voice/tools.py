"""Tools que el asistente de Vapi llama por el webhook (2.V2).

Cada tool recibe los argumentos (dict) y un `ToolContext`, y devuelve el texto que el
asistente usa para seguir la conversación. Todo pasa por `core.contracts.registry`:
nada se manda a terceros, solo avisos a Ulises.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from django.utils import timezone

from core.contracts import InteractionKind, LeadSource, LeadStatus, normalize_phone
from core.contracts.registry import get_calendar, get_lead_repository, get_notifier
from core.notify import escape_md

log = logging.getLogger(__name__)

TZ = ZoneInfo("America/Argentina/Cordoba")
SLOT_MINUTES = 30  # resolución con la que se busca disponibilidad
SEARCH_DAYS = 14  # hasta dónde se busca
MAX_DAYS_OFFERED = 3  # cuántos días distintos se ofrecen
CALLBACK_MINUTES = 15  # duración del evento "Llamar a ..."

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

NO_SERVICE = (
    "SIN_SERVICIO: el servicio de llamadas no está disponible en este momento. "
    "Pedile disculpas, decile que le escriba a Ulises por WhatsApp desde la web del "
    "estudio y terminá la llamada amablemente."
)
TOOL_ERROR = (
    "ERROR: no se pudo completar la acción. Decile que Ulises se va a comunicar igual "
    "con los datos que dejó."
)

CALENDAR_FAIL_NOTE = "⚠️ (no se pudo agendar en el calendario: agendalo a mano)"


@dataclass
class ToolContext:
    call_id: str = ""
    now: datetime | None = None

    def current(self) -> datetime:
        return self.now or timezone.now()


class ToolArgumentError(ValueError):
    """Argumentos inválidos: el mensaje es el texto para el asistente."""


# --- Helpers ---------------------------------------------------------------------


def phone_e164(telefono: str) -> str:
    """`"3472 42-1234"` → `"+5493472421234"` (celular argentino, best effort).

    Si no quedan 10 dígitos (área + número) devuelve `"+"` + los dígitos crudos."""
    local = normalize_phone(telefono)
    if len(local) == 10:
        return f"+549{local}"
    digits = re.sub(r"\D", "", telefono or "")
    return f"+{digits}" if digits else ""


def _text_arg(args: dict[str, Any], name: str) -> str:
    value = args.get(name)
    return str(value).strip() if value is not None else ""


def _require(args: dict[str, Any], *names: str) -> dict[str, str]:
    values = {n: _text_arg(args, n) for n in names}
    missing = [n for n, v in values.items() if not v]
    if missing:
        raise ToolArgumentError(
            f"FALTAN_DATOS: falta {', '.join(missing)}. Pedíselo a la persona y volvé a intentar."
        )
    if "telefono" in values and len(re.sub(r"\D", "", values["telefono"])) < 8:
        raise ToolArgumentError(
            "TELEFONO_INVALIDO: el teléfono parece incompleto. Pedile el número con "
            "característica (por ejemplo 3472 42-1234) y volvé a intentar."
        )
    return values


def _hora(dt: datetime) -> str:
    return f"{dt.hour}" if dt.minute == 0 else f"{dt.hour}:{dt.minute:02d}"


def _dia(day: datetime, now: datetime) -> str:
    local_now = now.astimezone(TZ).date()
    delta = (day.date() - local_now).days
    base = f"{DIAS[day.weekday()]} {day.day} de {MESES[day.month - 1]}"
    if delta == 0:
        return f"hoy {base}"
    if delta == 1:
        return f"mañana {base}"
    return f"el {base}"


def fecha_natural(dt: datetime, now: datetime) -> str:
    """`"mañana jueves 1 de octubre a las 18:30"`."""
    local = dt.astimezone(TZ)
    return f"{_dia(local, now)} a las {_hora(local)}"


def _next_slot(now: datetime) -> datetime:
    local = now.astimezone(TZ).replace(second=0, microsecond=0)
    extra = (-local.minute) % SLOT_MINUTES
    if extra == 0 and now.astimezone(TZ) > local:
        extra = SLOT_MINUTES
    return local + timedelta(minutes=extra)


def free_ranges(now: datetime, max_days: int = MAX_DAYS_OFFERED) -> list[tuple[datetime, datetime]]:
    """Rangos libres `(inicio, fin)` en hora de Córdoba, de hasta `max_days` días distintos.

    `CalendarPort` solo tiene `is_available(dt)`: se recorre en pasos de 30 minutos."""
    cal = get_calendar()
    ranges: list[tuple[datetime, datetime]] = []
    days: set = set()
    step = timedelta(minutes=SLOT_MINUTES)
    t = _next_slot(now)
    end = t + timedelta(days=SEARCH_DAYS)
    while t < end:
        if cal.is_available(t):
            if ranges and ranges[-1][1] == t and ranges[-1][0].date() == t.date():
                ranges[-1] = (ranges[-1][0], t + step)
            else:
                if t.date() not in days and len(days) >= max_days:
                    break
                days.add(t.date())
                ranges.append((t, t + step))
        t = t + step
    return ranges


def describe_ranges(ranges: list[tuple[datetime, datetime]], now: datetime) -> str:
    parts = [f"{_dia(a, now)} entre las {_hora(a)} y las {_hora(b)}" for a, b in ranges]
    return "; ".join(parts)


def _availability_text(now: datetime) -> str:
    ranges = free_ranges(now)
    if not ranges:
        return (
            "SIN_HORARIOS: Ulises no tiene horarios libres en los próximos días. "
            "Decile que él se va a comunicar en cuanto pueda."
        )
    ejemplo = ranges[0][0].isoformat()
    return (
        f"Horarios libres de Ulises (hora de Córdoba): {describe_ranges(ranges, now)}. "
        f"Ahora es {fecha_natural(now, now)}. Ofrecé uno o dos. Para agendar, pasá "
        f"`cuando` en ISO 8601 con zona, por ejemplo {ejemplo}."
    )


def _parse_when(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ToolArgumentError(
            "FECHA_INVALIDA: `cuando` tiene que ser ISO 8601 con zona, por ejemplo "
            "2026-10-02T18:30:00-03:00. Volvé a intentar."
        ) from None
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        dt = dt.replace(tzinfo=TZ)  # sin zona: se asume hora de Córdoba
    return dt


# --- Tools -----------------------------------------------------------------------


def check_availability(args: dict[str, Any], ctx: ToolContext) -> str:
    return _availability_text(ctx.current())


def request_human_now(args: dict[str, Any], ctx: ToolContext) -> str:
    v = _require(args, "nombre", "negocio", "telefono")
    tel = phone_e164(v["telefono"])
    # Lo que dicta quien llama va escapado: el aviso sale con Markdown (links y formato).
    get_notifier().send_urgent(
        f"🔴 Quiere hablar ahora: {escape_md(v['nombre'])} ({escape_md(v['negocio'])})\n📞 {escape_md(tel)}",
        call_link=f"tel:{tel}",
    )
    log.info("request_human_now avisado (call %s)", ctx.call_id)
    return "Listo, le avisé a Ulises; si puede te llama en unos minutos."


def schedule_callback(args: dict[str, Any], ctx: ToolContext) -> str:
    v = _require(args, "nombre", "telefono", "cuando")
    now = ctx.current()
    when = _parse_when(v["cuando"])
    cal = get_calendar()
    if when <= now or not cal.is_available(when):
        ranges = free_ranges(now)
        alternativas = describe_ranges(ranges, now) if ranges else "no hay horarios libres cercanos"
        return (
            f"NO_DISPONIBLE: {fecha_natural(when, now)} Ulises no está disponible. "
            f"Alternativas (hora de Córdoba): {alternativas}. Proponé otra y volvé a agendar."
        )

    nombre, telefono = v["nombre"], v["telefono"]
    calendario_error = ""
    try:
        event_id = cal.create_event(f"Llamar a {nombre}", when, CALLBACK_MINUTES)
    except Exception as exc:  # 2.V5: el pedido no se pierde aunque falle el calendario
        calendario_error = type(exc).__name__
        event_id = ""
        log.warning(
            "schedule_callback: no se pudo crear el evento (%s: %s, call %s); sigo sin calendario",
            calendario_error, exc, ctx.call_id,
        )

    repo = get_lead_repository()
    lead = repo.find_by_phone(telefono)
    if lead is None:
        lead = repo.create_manual(
            nombre, telefono, status=LeadStatus.CONTACTAR, source=LeadSource.VOZ
        )
    cuando_txt = fecha_natural(when, now)
    extra: dict[str, Any] = {}
    if calendario_error:
        extra["calendario_error"] = calendario_error
    repo.add_interaction(
        lead.id,
        InteractionKind.CALLBACK,
        f"Pidió que lo llamen {cuando_txt} ({nombre}, {telefono})",
        origen="voz",
        cuando=when.isoformat(),
        telefono=telefono,
        event_id=event_id,
        vapi_call_id=ctx.call_id,
        **extra,
    )
    aviso = f"📅 Llamar a {escape_md(nombre)} {cuando_txt}\n📞 {escape_md(telefono)}"
    if calendario_error:
        aviso += f"\n{CALENDAR_FAIL_NOTE}"
    try:  # aviso silencioso a Ulises
        get_notifier().send(aviso)
    except Exception:
        log.exception("no se pudo avisar el callback agendado (call %s)", ctx.call_id)
    return f"Agendado: Ulises te llama {cuando_txt}."


TOOLS: dict[str, Callable[[dict[str, Any], ToolContext], str]] = {
    "check_availability": check_availability,
    "request_human_now": request_human_now,
    "schedule_callback": schedule_callback,
}
