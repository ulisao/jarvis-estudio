"""Webhook de Vapi, estado del widget (2.V2) y archivos del widget (2.V4)."""

from __future__ import annotations

import hmac
import json
import logging
import os

from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from . import webhook as vapi_webhook
from .assistant import SECRET_HEADER

log = logging.getLogger(__name__)


def _secret_ok(request) -> bool:
    expected = settings.VAPI_WEBHOOK_SECRET or ""
    if not expected:
        return False  # sin secreto configurado el webhook no acepta nada
    got = request.headers.get(SECRET_HEADER, "")
    return hmac.compare_digest(got.encode(), expected.encode())


@csrf_exempt
@require_POST
def webhook(request) -> HttpResponse:
    if not _secret_ok(request):
        log.warning("webhook de Vapi con secreto ausente o inválido")
        return HttpResponseForbidden()
    try:
        payload = json.loads(request.body)
    except ValueError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(message, dict) or not message.get("type"):
        return JsonResponse({"error": "falta message.type"}, status=400)
    body = vapi_webhook.dispatch(message)
    return JsonResponse(body or {})


# --- /voice/status -------------------------------------------------------------------


def _setting(name: str, default: str = "") -> str:
    value = getattr(settings, name, None)
    if value is None:
        value = os.environ.get(name, default)
    return value


def widget_origins() -> list[str]:
    """`VOICE_WIDGET_ORIGINS`: lista o string separado por comas (`*` = cualquiera)."""
    raw = getattr(settings, "VOICE_WIDGET_ORIGINS", None)
    if raw is None:
        raw = os.environ.get("VOICE_WIDGET_ORIGINS", "")
    if isinstance(raw, str):
        raw = raw.split(",")
    return [o.strip().rstrip("/") for o in raw if o and o.strip()]


def _cors(request, response: HttpResponse) -> HttpResponse:
    origin = request.headers.get("Origin", "")
    allowed = widget_origins()
    if origin and ("*" in allowed or origin.rstrip("/") in allowed):
        response["Access-Control-Allow-Origin"] = origin
        response["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response["Access-Control-Max-Age"] = "600"
    response["Vary"] = "Origin"
    return response


def assistant_id() -> str:
    from .models import VapiAssistant

    assistant = VapiAssistant.objects.order_by("-synced_at").first()
    return assistant.vapi_id if assistant else _setting("VAPI_ASSISTANT_ID")


def voice_status() -> dict:
    public_key = settings.VAPI_PUBLIC_KEY or ""
    asst = assistant_id() or ""
    data = {
        "enabled": False,
        "reason": "ok",
        "whatsapp_url": _setting("VOICE_WHATSAPP_URL"),
        "public_key": "",
        "assistant_id": "",
    }
    if not public_key or not asst:
        data["reason"] = "sin_configurar"
    elif not vapi_webhook.budget_ok():
        data["reason"] = "presupuesto"
    else:
        data.update(enabled=True, public_key=public_key, assistant_id=asst)
    return data


@require_http_methods(["GET", "OPTIONS"])
def status(request) -> HttpResponse:
    if request.method == "OPTIONS":
        return _cors(request, HttpResponse(status=204))
    response = JsonResponse(voice_status())
    response["Cache-Control"] = "no-store"
    return _cors(request, response)


# --- /voice/widget/<archivo> (2.V4) ---------------------------------------------------

WIDGET_FILES = {
    "jarvis-voice.js": "text/javascript; charset=utf-8",
    "jarvis-voice.css": "text/css; charset=utf-8",
    "demo.html": "text/html; charset=utf-8",
}


def widget_dir():
    return settings.BASE_DIR / "web_widget"


@require_http_methods(["GET", "HEAD"])
def widget_file(request, name: str) -> HttpResponse:
    """Sirve el widget desde Jarvis (lista cerrada de archivos, sin listar el directorio)."""
    content_type = WIDGET_FILES.get(name)
    if not content_type:
        raise Http404
    try:
        body = (widget_dir() / name).read_bytes()
    except OSError:
        raise Http404
    response = HttpResponse(body, content_type=content_type)
    # Corto a propósito: un cambio del widget llega a la web del estudio en minutos.
    response["Cache-Control"] = "public, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    if name != "demo.html":
        # <script src> / <link> desde otro origen no necesitan CORS, pero no molesta.
        response["Access-Control-Allow-Origin"] = "*"
        response["Cross-Origin-Resource-Policy"] = "cross-origin"
    return response
