"""Webhook de Telegram y página "Llamar" (redirección a `tel:`)."""

from __future__ import annotations

import hmac
import json
import logging
import re

from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.utils.html import escape
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .router import is_owner, parse_update, router

log = logging.getLogger(__name__)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
_PHONE_RE = re.compile(r"^\+?\d{6,15}$")


@csrf_exempt
@require_POST
def webhook(request, secret: str) -> HttpResponse:
    expected = settings.TELEGRAM_WEBHOOK_SECRET or ""
    # Sin secreto configurado el webhook no existe; path equivocado -> 404 (no revela nada).
    if not expected or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise Http404
    header = request.headers.get(SECRET_HEADER, "")
    if not hmac.compare_digest(header.encode(), expected.encode()):
        log.warning("webhook de Telegram con header de secreto inválido")
        return HttpResponseForbidden()
    try:
        update = json.loads(request.body)
        if not isinstance(update, dict):
            raise ValueError("update no es un objeto")
    except ValueError:
        log.warning("webhook de Telegram con JSON inválido")
        return HttpResponse(status=200)  # 200: que Telegram no reintente basura
    try:
        incoming = parse_update(update)
        if incoming.kind == "text" and incoming.text.strip() and is_owner(incoming.chat_id):
            # Lenguaje natural (LLM, lento y pago): fuera del request; gunicorn mata a los 30 s.
            from .tasks import process_natural_text

            process_natural_text.delay(incoming.update_id, incoming.chat_id, incoming.message_id, incoming.text)
        else:
            router.dispatch(update)
    except Exception:  # un handler roto no debe hacer que Telegram reintente en loop
        log.exception("error despachando update %s", update.get("update_id"))
    return HttpResponse(status=200)


@require_GET
def call_redirect(request, numero: str) -> HttpResponse:
    """Página mínima que abre el marcador. Telegram no deja poner `tel:` en botones."""
    if not _PHONE_RE.match(numero):
        raise Http404
    tel = escape(f"tel:{numero}")
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Llamar {escape(numero)}</title>"
        f"<meta http-equiv='refresh' content='0;url={tel}'></head>"
        "<body style='font-family:sans-serif;text-align:center;padding-top:3em'>"
        f"<a href='{tel}' style='font-size:2em'>📞 Llamar {escape(numero)}</a>"
        "</body></html>"
    )
    return HttpResponse(html)
