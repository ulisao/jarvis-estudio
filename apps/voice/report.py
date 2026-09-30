"""Registro de llamadas (2.V3): tool-calls con datos del cliente y `end-of-call-report`.

Datos del cliente (nombre/teléfono/negocio) — dos fuentes, se combinan:

1. Cuando una tool-call `request_human_now` / `schedule_callback` sale bien,
   `capture_tool_call` crea o completa un `Call` provisional (`reportado=False`).
2. En el reporte se leen además las tool-calls de `artifact.messages`
   (`role="tool_calls"`, con su `tool_call_result`), por si (1) no llegó a guardarse.

El reporte (Vapi lo reintenta) es idempotente por `call.id`: si el `Call` ya está
`reportado`, no hace nada (ni costo, ni lead, ni aviso).
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from decimal import Decimal
from typing import Any

from celery import current_app
from django.db import transaction

from core import costs
from core.contracts import InteractionKind, LeadSource, LeadStatus
from core.contracts.registry import get_lead_repository

from .call_log import call_dict, to_contract
from .models import Call

log = logging.getLogger(__name__)

NOTIFY_TASK = "apps.bot.tasks.notify_call_summary"
CLIENT_TOOLS = ("request_human_now", "schedule_callback")
# Las tools devuelven "CODIGO: ..." cuando no hicieron nada (FALTAN_DATOS, ERROR, ...).
_TOOL_FAILURE = re.compile(r"^[A-Z_]{4,}:")
ABANDONO_SEG = 20  # menos que esto sin datos = abandono
ABANDONO_REASONS = {
    "silence-timed-out",
    "customer-did-not-answer",
    "customer-busy",
    "customer-did-not-give-microphone-permission",
    "assistant-not-found",
    "assistant-not-valid",
}


def tool_succeeded(result: Any) -> bool:
    return not _TOOL_FAILURE.match(str(result or "").strip())


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _apply_tool(obj: Call, name: str, args: dict[str, Any], *, fill_only: bool = False) -> None:
    """Copia los datos del cliente y marca el resultado. `fill_only` no pisa lo que haya."""
    for field in ("nombre", "telefono", "negocio"):
        value = _text(args.get(field))[: Call._meta.get_field(field).max_length]
        if value and not (fill_only and getattr(obj, field)):
            setattr(obj, field, value)
    if name == "request_human_now":
        obj.derivado = True
    elif name == "schedule_callback":
        obj.callback_pendiente = True


def capture_tool_call(vapi_call_id: str, name: str, args: dict[str, Any], result: str) -> None:
    """Guarda en el `Call` provisional los datos de una tool-call que salió bien."""
    if not vapi_call_id or name not in CLIENT_TOOLS or not tool_succeeded(result):
        return
    with transaction.atomic():
        obj, _ = Call.objects.get_or_create(vapi_call_id=vapi_call_id)
        obj = Call.objects.select_for_update().get(pk=obj.pk)
        _apply_tool(obj, name, args)
        obj.save()


# --- Parseo del reporte -------------------------------------------------------------


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else None


def _first(*values: Any) -> Any:
    for v in values:
        if v not in (None, ""):
            return v
    return None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def duration_seconds(message: dict[str, Any]) -> int:
    call = _dict(message.get("call"))
    raw = _first(message.get("durationSeconds"), call.get("durationSeconds"))
    if raw is not None:
        try:
            return max(0, round(float(raw)))
        except (TypeError, ValueError):
            pass
    start = _parse_dt(_first(message.get("startedAt"), call.get("startedAt")))
    end = _parse_dt(_first(message.get("endedAt"), call.get("endedAt")))
    if start and end and end >= start:
        return round((end - start).total_seconds())
    return 0


def report_tool_calls(message: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Tool-calls de clientes que salieron bien según `artifact.messages` (o `messages`)."""
    artifact = _dict(message.get("artifact"))
    msgs = artifact.get("messages") or message.get("messages") or []
    if not isinstance(msgs, list):
        return []
    results: dict[str, str] = {}
    for m in msgs:
        if isinstance(m, dict) and m.get("role") == "tool_call_result" and m.get("toolCallId"):
            results[str(m["toolCallId"])] = _text(m.get("result"))
    out = []
    for m in msgs:
        if not (isinstance(m, dict) and m.get("role") == "tool_calls"):
            continue
        for tc in m.get("toolCalls") or []:
            if not isinstance(tc, dict):
                continue
            fn = _dict(tc.get("function"))
            name = _text(fn.get("name") or tc.get("name"))
            if name not in CLIENT_TOOLS:
                continue
            result = results.get(str(tc.get("id") or ""))
            if result is not None and not tool_succeeded(result):
                continue
            out.append((name, _args(fn.get("arguments"))))
    return out


def resultado_for(obj: Call, ended_reason: str) -> str:
    if obj.callback_pendiente:
        return Call.Resultado.CALLBACK_AGENDADO
    if obj.derivado:
        return Call.Resultado.DERIVADO_AHORA
    reason = ended_reason or ""
    if obj.duracion_seg < ABANDONO_SEG or reason in ABANDONO_REASONS or "error" in reason:
        return Call.Resultado.ABANDONO
    return Call.Resultado.SIN_DATOS


def _fill_from_report(obj: Call, message: dict[str, Any]) -> Decimal | None:
    """Completa `obj` con el reporte. Devuelve el costo informado (o None)."""
    call = _dict(message.get("call"))
    artifact = _dict(message.get("artifact"))
    analysis = _dict(message.get("analysis")) or _dict(call.get("analysis"))

    for name, args in report_tool_calls(message):
        _apply_tool(obj, name, args, fill_only=True)

    obj.duracion_seg = duration_seconds(message)
    obj.ended_reason = _text(_first(message.get("endedReason"), call.get("endedReason")))[:100]
    obj.resumen = _text(_first(analysis.get("summary"), message.get("summary"), call.get("summary")))
    obj.transcript = _text(_first(message.get("transcript"), artifact.get("transcript")))
    obj.recording_url = _text(
        _first(message.get("recordingUrl"), artifact.get("recordingUrl"), message.get("stereoRecordingUrl"))
    )[:500]
    obj.transcript_url = _text(
        _first(message.get("transcriptUrl"), artifact.get("transcriptUrl"), obj.recording_url)
    )[:500]
    started = _parse_dt(_first(message.get("startedAt"), call.get("startedAt"), call.get("createdAt")))
    if started is not None:
        obj.created_at = started
    obj.resultado = resultado_for(obj, obj.ended_reason)

    raw_cost = _first(message.get("cost"), call.get("cost"))
    if raw_cost is None:
        return None
    try:
        cost = costs.to_usd(raw_cost)
    except ValueError:
        log.warning("costo inválido en el reporte de Vapi: %r", raw_cost)
        return None
    obj.costo_usd = cost.quantize(Decimal("0.0001"))
    return cost


def _associate_lead(obj: Call) -> None:
    if not obj.telefono:
        return
    repo = get_lead_repository()
    lead = repo.find_by_phone(obj.telefono)
    if lead is None:
        lead = repo.create_manual(
            obj.nombre or obj.negocio or "Llamada de voz",
            obj.telefono,
            status=LeadStatus.CONTACTAR,
            source=LeadSource.VOZ,
        )
    quien = obj.nombre + (f" ({obj.negocio})" if obj.negocio else "")
    texto = obj.resumen or f"Llamada de voz de {quien or obj.telefono}: {obj.resultado}"
    repo.add_interaction(
        lead.id,
        InteractionKind.LLAMADA,
        texto,
        origen="voz",
        vapi_call_id=obj.vapi_call_id,
        resultado=obj.resultado,
        duracion_seg=obj.duracion_seg,
        costo_usd=str(obj.costo_usd),
        nombre=obj.nombre,
        negocio=obj.negocio,
        telefono=obj.telefono,
    )
    obj.lead_id = lead.id
    if obj.callback_pendiente:
        _ensure_callback_interaction(repo, lead.id, obj)


def _ensure_callback_interaction(repo: Any, lead_id: int, obj: Call) -> None:
    """2.V5: si el `Call` quedó para devolver (p. ej. por el botón "Lo llamo después",
    que llega antes que el lead exista) y el lead no tiene un `callback` de esta
    llamada (el de `schedule_callback` trae `vapi_call_id`), lo registra."""
    for inter in repo.interactions(lead_id):
        if inter.kind == InteractionKind.CALLBACK and inter.extra.get("vapi_call_id") == obj.vapi_call_id:
            return
    quien = obj.nombre or obj.telefono
    repo.add_interaction(
        lead_id,
        InteractionKind.CALLBACK,
        f"Quedó para devolverle la llamada ({quien})",
        origen="voz",
        telefono=obj.telefono,
        vapi_call_id=obj.vapi_call_id,
    )


def notify(obj: Call) -> None:
    try:
        current_app.send_task(NOTIFY_TASK, args=[call_dict(to_contract(obj))])
    except Exception:
        log.exception("no se pudo encolar el resumen de la llamada %s", obj.vapi_call_id)


def handle_report(message: dict[str, Any]) -> Call | None:
    """Procesa un `end-of-call-report`. Devuelve el `Call` o None (sin id / repetido)."""
    vapi_call_id = _text(_dict(message.get("call")).get("id"))
    if not vapi_call_id:
        log.warning("end-of-call-report sin call.id: ignorado")
        return None
    with transaction.atomic():
        obj, _ = Call.objects.get_or_create(vapi_call_id=vapi_call_id)
        obj = Call.objects.select_for_update().get(pk=obj.pk)
        if obj.reportado:
            log.info("end-of-call-report repetido (call %s): ignorado", vapi_call_id)
            return None
        cost = _fill_from_report(obj, message)
        obj.reportado = True
        try:
            with transaction.atomic():
                _associate_lead(obj)
        except Exception:
            log.exception("no se pudo asociar el lead de la llamada %s", vapi_call_id)
        obj.save()
        if cost is not None:
            call = _dict(message.get("call"))
            breakdown = _first(message.get("costBreakdown"), call.get("costBreakdown")) or {}
            costs.track(
                "vapi",
                "llamada",
                cost,
                vapi_call_id=vapi_call_id,
                duracion_seg=obj.duracion_seg,
                breakdown=breakdown if isinstance(breakdown, dict) else {},
            )
        else:
            log.warning("end-of-call-report sin costo (call %s)", vapi_call_id)
    notify(obj)
    return obj
