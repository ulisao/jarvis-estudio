"""Despacho de los mensajes del Server URL de Vapi (2.V2).

Vapi manda `POST {"message": {"type": ..., "call": {...}, ...}}`. Cada tipo tiene un
handler en `HANDLERS` que recibe el `message` (dict) y devuelve el cuerpo JSON de la
respuesta (o `None` → 200 vacío).

Punto de extensión (2.V3): registrar el handler del reporte con

    from apps.voice.webhook import register

    @register("end-of-call-report")
    def handle_report(message: dict) -> dict | None: ...

o reemplazar `HANDLERS["end-of-call-report"]`. Hoy es un no-op.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from core import costs

from .tools import NO_SERVICE, TOOL_ERROR, TOOLS, ToolArgumentError, ToolContext

log = logging.getLogger(__name__)

VAPI_ESTIMATE_USD = "0.60"  # estimado por llamada (5 min máx.)
REJECT_MESSAGE = (
    "Ahora no podemos atender llamadas. Escribinos por WhatsApp desde la web del estudio."
)

Handler = Callable[[dict[str, Any]], dict[str, Any] | None]
HANDLERS: dict[str, Handler] = {}


def register(message_type: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[message_type] = fn
        return fn

    return deco


def budget_ok() -> bool:
    return costs.allow("vapi", VAPI_ESTIMATE_USD)


def call_id(message: dict[str, Any]) -> str:
    call = message.get("call")
    return str(call.get("id") or "") if isinstance(call, dict) else ""


def dispatch(message: dict[str, Any]) -> dict[str, Any] | None:
    handler = HANDLERS.get(str(message.get("type") or ""))
    if handler is None:
        log.debug("mensaje de Vapi ignorado: %s", message.get("type"))
        return None
    return handler(message)


# --- tool-calls --------------------------------------------------------------------


def _tool_calls(message: dict[str, Any]) -> list[dict[str, Any]]:
    """`toolCallList` (formato actual), `toolCalls` o `toolWithToolCallList[].toolCall`."""
    for key in ("toolCallList", "toolCalls"):
        items = message.get(key)
        if isinstance(items, list) and items:
            return [c for c in items if isinstance(c, dict)]
    items = message.get("toolWithToolCallList")
    if isinstance(items, list):
        return [c["toolCall"] for c in items if isinstance(c, dict) and isinstance(c.get("toolCall"), dict)]
    return []


def _arguments(fn: dict[str, Any]) -> dict[str, Any]:
    raw = fn.get("arguments")
    if raw in (None, ""):
        return {}
    if isinstance(raw, str):
        raw = json.loads(raw)  # ValueError si no es JSON
    if not isinstance(raw, dict):
        raise ValueError("arguments no es un objeto")
    return raw


def run_tool_call(tool_call: dict[str, Any], ctx: ToolContext) -> str:
    fn = tool_call.get("function") if isinstance(tool_call.get("function"), dict) else {}
    name = str(fn.get("name") or tool_call.get("name") or "")
    tool = TOOLS.get(name)
    if tool is None:
        log.warning("tool desconocida de Vapi: %r (call %s)", name, ctx.call_id)
        return f"ERROR: la herramienta {name!r} no existe. Seguí la conversación sin usarla."
    try:
        args = _arguments(fn)
    except ValueError:
        log.warning("argumentos inválidos para %s (call %s)", name, ctx.call_id)
        return "ERROR: argumentos inválidos. Volvé a intentar con los datos completos."
    try:
        return tool(args, ctx)
    except ToolArgumentError as exc:
        return str(exc)
    except Exception:
        log.exception("falló la tool %s (call %s)", name, ctx.call_id)
        return TOOL_ERROR


@register("tool-calls")
def handle_tool_calls(message: dict[str, Any]) -> dict[str, Any]:
    ctx = ToolContext(call_id=call_id(message))
    calls = _tool_calls(message)
    if calls and not budget_ok():
        log.warning("presupuesto de voz cortado: tools rechazadas (call %s)", ctx.call_id)
        return {"results": [{"toolCallId": c.get("id", ""), "result": NO_SERVICE} for c in calls]}
    return {
        "results": [
            {"toolCallId": c.get("id", ""), "result": run_tool_call(c, ctx)} for c in calls
        ]
    }


# --- assistant-request / status-update / end-of-call-report ------------------------


@register("assistant-request")
def handle_assistant_request(message: dict[str, Any]) -> dict[str, Any]:
    """Solo llega con número telefónico (no lo usamos); con el widget web no hay."""
    if not budget_ok():
        log.warning("assistant-request rechazado por presupuesto (call %s)", call_id(message))
        return {"error": REJECT_MESSAGE}
    from .models import VapiAssistant

    assistant = VapiAssistant.objects.order_by("-synced_at").first()
    if assistant is None:
        return {"error": REJECT_MESSAGE}
    return {"assistantId": assistant.vapi_id}


@register("status-update")
def handle_status_update(message: dict[str, Any]) -> None:
    if message.get("status") == "in-progress" and not budget_ok():
        # Con el widget web no se puede rechazar la llamada desde acá: queda registrado y
        # la primera tool que use el asistente le dice que no hay servicio.
        log.warning("llamada iniciada con el presupuesto de voz cortado (call %s)", call_id(message))
    return None


@register("end-of-call-report")
def handle_end_of_call_report(message: dict[str, Any]) -> None:
    """No-op hasta 2.V3 (guarda `Call`, `costs.track`, lead)."""
    return None
