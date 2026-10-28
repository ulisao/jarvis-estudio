"""Avisos de voz (2.T1): aviso urgente "quiere hablar ahora", recordatorio de
"Lo llamo después" y resumen de cada llamada terminada.

Interfaz para el Agente Voz (que no importa `apps.bot`):

- Aviso urgente: `get_notifier().send_urgent(texto, call_link="tel:+54...")`. El texto
  canónico es el de `format_urgent` ("🔴 Quiere hablar ahora: <nombre> (<negocio>)"
  + línea "📞 <teléfono>"). `TelegramNotifier.send_urgent` normaliza lo que llegue con
  `normalize_urgent`: si no empieza con 🔴 le agrega el prefijo, y si falta la línea
  📞 la agrega desde `call_link` (nunca duplica ninguna de las dos).
- Resumen de llamada: `send_task("apps.bot.tasks.notify_call_summary", args=[call_dict])`
  con `call_dict = call_to_dict(call)` (ver `call_from_dict` para el formato).
"""

from __future__ import annotations

import logging
from dataclasses import fields
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings

from core.contracts import registry
from core.contracts.types import Call, SentMessage

from .brief import escape_md
from .telegram_api import phone_digits

log = logging.getLogger(__name__)

URGENT_MARK = "🔴"
URGENT_PREFIX = f"{URGENT_MARK} Quiere hablar ahora: "
PHONE_MARK = "📞"
CALLBACK_DELAY_SECONDS = 2 * 60 * 60  # "Lo llamo después" = recordatorio a 2 horas
ADMIN_NOTE = "(admin: desde la LAN o con Cloudflare Access)"


# --- Aviso urgente ----------------------------------------------------------------


def format_urgent(nombre: str, negocio: str = "", telefono: str = "") -> str:
    """"🔴 Quiere hablar ahora: <nombre> (<negocio>)\\n📞 <teléfono>".

    Sin `negocio` no van los paréntesis; sin `telefono` no va la línea 📞. El aviso sale con
    `parse_mode` Markdown, así que los tres valores (los dicta quien llama) van con `escape_md`:
    si no, un nombre como `[x](https://...)` se vuelve un link.
    """
    nombre = (nombre or "").strip() or "Alguien"
    negocio = (negocio or "").strip()
    text = f"{URGENT_PREFIX}{escape_md(nombre)}"
    if negocio:
        text += f" ({escape_md(negocio)})"
    telefono = (telefono or "").strip()
    if telefono:
        text += f"\n{PHONE_MARK} {escape_md(telefono)}"
    return text


def normalize_urgent(text: str, call_link: str | None = None) -> str:
    """Aplica el formato de `format_urgent` a un texto que ya puede venir formateado.

    - Si no empieza con 🔴 se le antepone `URGENT_PREFIX` (el único uso de
      `send_urgent` es "quiere hablar ahora"); si ya empieza con 🔴 queda igual.
    - Si hay `call_link` `tel:` y el texto no tiene línea 📞, se agrega "📞 +<dígitos>"
      (Telegram lo hace tocable).
    """
    body = (text or "").strip()
    if not body.startswith(URGENT_MARK):
        body = f"{URGENT_PREFIX}{body}" if body else URGENT_PREFIX.rstrip(": ")
    if call_link and call_link.lower().startswith("tel:") and PHONE_MARK not in body:
        digits = phone_digits(call_link)
        if digits:
            body += f"\n{PHONE_MARK} +{digits}"
    return body


def who_from_urgent(text: str) -> str:
    """"Ana (Panadería)" a partir de la primera línea de un aviso urgente ("" si no hay)."""
    first = (text or "").split("\n", 1)[0].strip()
    if first.startswith(URGENT_PREFIX):
        return first[len(URGENT_PREFIX):].strip()
    if first.startswith(URGENT_MARK):
        return first[len(URGENT_MARK):].strip()
    return ""


def reminder_text(digits: str, who: str = "", *, markdown: bool = True) -> str:
    """`who` sale del texto del aviso (lo que dijo quien llama): escapado para Markdown, o tal
    cual con `markdown=False` (cuando el mensaje se manda como texto plano)."""
    text = f"⏰ Recordatorio: llamar a +{digits}"
    if not who:
        return text
    return f"{text} ({escape_md(who) if markdown else who})"


# --- Resumen de llamada -------------------------------------------------------------


def admin_lead_url(lead_id: int, base_url: str | None = None) -> str:
    base = (base_url if base_url is not None else settings.PUBLIC_BASE_URL) or ""
    return f"{base.rstrip('/')}/admin/leads/lead/{lead_id}/change/"


def format_duration(seconds: int) -> str:
    seconds = max(int(seconds or 0), 0)
    minutes, secs = divmod(seconds, 60)
    return f"{minutes} min {secs:02d} s" if minutes else f"{secs} s"


def format_call_summary(call: Call, lead_nombre: str = "") -> str:
    """Texto del resumen (Markdown legacy de Telegram, texto libre escapado)."""
    who = call.nombre.strip() or "Sin nombre"
    if lead_nombre and lead_nombre.strip() and lead_nombre.strip() != who:
        who = f"{who} ({lead_nombre.strip()})"
    lines = [f"📞 *Llamada terminada* — {escape_md(who)}"]
    costo = Decimal(call.costo_usd or 0).quantize(Decimal("0.01"))
    lines.append(
        f"⏱ {format_duration(call.duracion_seg)} · 💵 USD {costo} · "
        f"Resultado: {escape_md(call.resultado or 'sin resultado')}"
    )
    if call.telefono:
        lines.append(f"Tel: {escape_md(call.telefono)}")
    if call.callback_pendiente:
        lines.append("⚠️ Pidió que lo llamen")
    lines.append("")
    lines.append(escape_md(call.resumen.strip()) if call.resumen.strip() else "_Sin resumen_")
    lines.append("")
    if call.lead_id:
        lines.append(f"Ficha: {admin_lead_url(call.lead_id)} {ADMIN_NOTE}")
    else:
        lines.append("Sin lead asociado")
    if call.transcript_url:
        lines.append(f"Transcripción: {call.transcript_url}")
    return "\n".join(lines)


def notify_call_summary(call: Call) -> SentMessage:
    """Manda a Ulises el resumen de una llamada terminada. Lanza si falla el envío."""
    lead_nombre = ""
    if call.lead_id:
        try:
            lead = registry.get_lead_repository().get(call.lead_id)
            lead_nombre = lead.nombre if lead else ""
        except Exception:  # el nombre del negocio es cosmético
            log.exception("notify_call_summary: no se pudo leer el lead %s", call.lead_id)
    return registry.get_notifier().send(format_call_summary(call, lead_nombre))


# --- Serialización de Call (para send_task) ----------------------------------------

_CALL_FIELDS = {f.name for f in fields(Call)}


def call_to_dict(call: Call) -> dict[str, Any]:
    """`Call` -> dict JSON-serializable (`costo_usd` str, `created_at` ISO 8601)."""
    data = {name: getattr(call, name) for name in _CALL_FIELDS}
    data["costo_usd"] = str(call.costo_usd)
    data["created_at"] = call.created_at.isoformat() if call.created_at else None
    return data


def call_from_dict(data: dict[str, Any]) -> Call:
    """Inverso tolerante de `call_to_dict`. Claves desconocidas se ignoran; faltantes
    toman defaults (`id=0`, `vapi_call_id=""`, `duracion_seg=0`, `costo_usd="0"`).
    `created_at` naive se asume UTC."""
    raw = {k: v for k, v in (data or {}).items() if k in _CALL_FIELDS}
    try:
        costo = Decimal(str(raw.get("costo_usd") or "0"))
    except InvalidOperation:
        costo = Decimal("0")
    created = raw.get("created_at")
    if isinstance(created, str) and created:
        created = datetime.fromisoformat(created.replace("Z", "+00:00"))
    if isinstance(created, datetime) and created.tzinfo is None:
        created = created.replace(tzinfo=dt_timezone.utc)
    lead_id = raw.get("lead_id")
    return Call(
        id=int(raw.get("id") or 0),
        vapi_call_id=str(raw.get("vapi_call_id") or ""),
        duracion_seg=int(raw.get("duracion_seg") or 0),
        costo_usd=costo,
        resultado=str(raw.get("resultado") or ""),
        resumen=str(raw.get("resumen") or ""),
        lead_id=int(lead_id) if lead_id not in (None, "") else None,
        transcript_url=str(raw.get("transcript_url") or ""),
        nombre=str(raw.get("nombre") or ""),
        telefono=str(raw.get("telefono") or ""),
        callback_pendiente=bool(raw.get("callback_pendiente")),
        created_at=created or None,
    )
