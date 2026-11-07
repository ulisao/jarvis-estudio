"""Cliente mínimo de la Bot API de Telegram por HTTP (httpx), sincrónico.

Decisión [1.T1]: no se usa `Application` de python-telegram-bot (es async y trae su
propio loop/polling); para un solo usuario alcanza con `POST /bot<token>/<método>`.
Todo se mockea con respx en tests.

`OwnerBot` **no recibe `chat_id`**: siempre habla con `TELEGRAM_OWNER_CHAT_ID`. Así es
imposible, por construcción, mandarle algo a otro chat.
"""

from __future__ import annotations

import json
import logging
from contextlib import ExitStack
from typing import Any

import httpx
from django.conf import settings

from core.contracts.types import Button, ButtonRows, MediaItem

log = logging.getLogger(__name__)

API_BASE = "https://api.telegram.org"
MAX_TEXT = 4096  # límite de Telegram para sendMessage/editMessageText
DEFAULT_PARSE_MODE = "Markdown"


class TelegramError(Exception):
    """Error de la Bot API (`ok: false`) o de red."""

    def __init__(self, description: str, error_code: int | None = None) -> None:
        super().__init__(f"{error_code or '-'}: {description}")
        self.description = description
        self.error_code = error_code


class TelegramNotConfigured(TelegramError):
    """Falta `TELEGRAM_BOT_TOKEN` o `TELEGRAM_OWNER_CHAT_ID`."""


def phone_digits(call_link: str) -> str:
    """`"tel:+54 9 3472 55-5555"` -> `"5493472555555"` (solo dígitos)."""
    raw = call_link[4:] if call_link.lower().startswith("tel:") else call_link
    return "".join(ch for ch in raw if ch.isdigit())


def call_redirect_url(digits: str, public_base_url: str | None = None) -> str | None:
    """URL https propia que abre el marcador (`/tg/llamar/<+digitos>`).

    Telegram no acepta `tel:` en botones inline; esta página redirige a `tel:`.
    Devuelve `None` si `PUBLIC_BASE_URL` no es https (Telegram rechazaría el botón).
    """
    base = (public_base_url if public_base_url is not None else settings.PUBLIC_BASE_URL) or ""
    if not base.startswith("https://") or not digits:
        return None
    return f"{base.rstrip('/')}/tg/llamar/+{digits}"


def button_to_json(button: Button, public_base_url: str | None = None) -> dict[str, str] | None:
    """Un `Button` del contrato -> botón de `inline_keyboard`. `None` si no se puede
    representar (un `tel:` sin `PUBLIC_BASE_URL` https)."""
    if button.callback_data is not None:
        return {"text": button.text, "callback_data": button.callback_data}
    url = button.url or ""
    if url.lower().startswith("tel:"):
        redirect = call_redirect_url(phone_digits(url), public_base_url)
        if redirect is None:
            log.warning("botón tel: omitido: PUBLIC_BASE_URL no es https")
            return None
        url = redirect
    return {"text": button.text, "url": url}


def keyboard_to_json(buttons: ButtonRows | None, public_base_url: str | None = None) -> dict | None:
    """`ButtonRows` -> `reply_markup` (`None` si no queda ningún botón)."""
    if not buttons:
        return None
    rows = []
    for row in buttons:
        converted = [b for b in (button_to_json(x, public_base_url) for x in row) if b]
        if converted:
            rows.append(converted)
    return {"inline_keyboard": rows} if rows else None


def _truncate(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


class OwnerBot:
    """Bot API atada al chat del owner. Todos los parámetros salen de settings si no
    se pasan (así se instancia sin argumentos)."""

    def __init__(
        self,
        token: str | None = None,
        owner_chat_id: str | int | None = None,
        *,
        timeout: float = 10.0,
        parse_mode: str | None = DEFAULT_PARSE_MODE,
    ) -> None:
        self._token = token
        self._owner = owner_chat_id
        self.timeout = timeout
        self.parse_mode = parse_mode

    # --- config ---------------------------------------------------------------
    @property
    def token(self) -> str:
        token = self._token if self._token is not None else settings.TELEGRAM_BOT_TOKEN
        if not token:
            raise TelegramNotConfigured("falta TELEGRAM_BOT_TOKEN")
        return token

    @property
    def owner_chat_id(self) -> str:
        owner = self._owner if self._owner is not None else settings.TELEGRAM_OWNER_CHAT_ID
        if owner in (None, ""):
            raise TelegramNotConfigured("falta TELEGRAM_OWNER_CHAT_ID")
        return str(owner)

    # --- HTTP -----------------------------------------------------------------
    def call(self, method: str, payload: dict[str, Any] | None = None) -> Any:
        """Llama un método de la Bot API y devuelve `result`. Lanza `TelegramError`."""
        url = f"{API_BASE}/bot{self.token}/{method}"
        try:
            resp = httpx.post(url, json=payload or {}, timeout=self.timeout)
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            # No loguear la URL: tiene el token.
            raise TelegramError(f"{method}: {type(exc).__name__}") from None
        if not data.get("ok"):
            raise TelegramError(data.get("description", "error desconocido"), data.get("error_code"))
        return data.get("result")

    def call_multipart(self, method: str, data: dict[str, Any], files: dict[str, Any], *, timeout: float = 120.0) -> Any:
        """Como `call`, pero con subida de archivos (`multipart/form-data`)."""
        url = f"{API_BASE}/bot{self.token}/{method}"
        try:
            resp = httpx.post(url, data=data, files=files, timeout=timeout)
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramError(f"{method}: {type(exc).__name__}") from None
        if not body.get("ok"):
            raise TelegramError(body.get("description", "error desconocido"), body.get("error_code"))
        return body.get("result")

    def send_media(self, group: list[MediaItem], *, silent: bool = True) -> Any:
        """Un grupo de `chunk_media`: álbum (2 a 10 fotos), una foto, un video o un documento."""
        data: dict[str, Any] = {"chat_id": self.owner_chat_id, "disable_notification": "true" if silent else "false"}
        first = group[0]
        with ExitStack() as stack:
            if first.kind == "photo" and len(group) > 1:
                files, media = {}, []
                for i, item in enumerate(group):
                    files[f"f{i}"] = (item.name, stack.enter_context(open(item.path, "rb")))
                    media.append({"type": "photo", "media": f"attach://f{i}"})
                data["media"] = json.dumps(media)
                return self.call_multipart("sendMediaGroup", data, files)
            method, field = {"photo": ("sendPhoto", "photo"), "video": ("sendVideo", "video")}.get(
                first.kind, ("sendDocument", "document")
            )
            files = {field: (first.name, stack.enter_context(open(first.path, "rb")))}
            return self.call_multipart(method, data, files)

    def _call_with_parse_fallback(self, method: str, payload: dict[str, Any]) -> Any:
        """Con `parse_mode`, si Telegram no puede parsear el markup, reintenta en texto plano
        (nombres de comercios con `_` o `*` rompen Markdown)."""
        if self.parse_mode:
            payload = {**payload, "parse_mode": self.parse_mode}
        try:
            return self.call(method, payload)
        except TelegramError as exc:
            if "parse_mode" in payload and "can't parse entities" in exc.description.lower():
                payload = {k: v for k, v in payload.items() if k != "parse_mode"}
                return self.call(method, payload)
            raise

    # --- métodos usados por el bot ----------------------------------------------
    def send_message(
        self,
        text: str,
        buttons: ButtonRows | None = None,
        *,
        silent: bool = True,
        public_base_url: str | None = None,
    ) -> dict[str, Any]:
        """`sendMessage` al owner. Devuelve el `Message` de Telegram."""
        payload: dict[str, Any] = {
            "chat_id": self.owner_chat_id,
            "text": _truncate(text),
            "disable_notification": silent,
            "link_preview_options": {"is_disabled": True},
        }
        markup = keyboard_to_json(buttons, public_base_url)
        if markup:
            payload["reply_markup"] = markup
        return self._call_with_parse_fallback("sendMessage", payload)

    def edit_message_text(
        self, message_id: int, text: str, buttons: ButtonRows | None = None, *, plain: bool = False
    ) -> Any:
        """`editMessageText` de un mensaje del chat del owner (sin botones si `buttons` es None).
        `plain=True` manda sin `parse_mode`: para reusar `message.text`, que Telegram devuelve
        sin los escapes (con Markdown, un `[x](url)` del cliente volvería a ser un link)."""
        payload: dict[str, Any] = {
            "chat_id": self.owner_chat_id,
            "message_id": message_id,
            "text": _truncate(text),
            "link_preview_options": {"is_disabled": True},
        }
        markup = keyboard_to_json(buttons)
        if markup:
            payload["reply_markup"] = markup
        if plain:
            return self.call("editMessageText", payload)
        return self._call_with_parse_fallback("editMessageText", payload)

    def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> Any:
        """Cierra el "cargando" del botón; `text` aparece como toast."""
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text[:200]
        return self.call("answerCallbackQuery", payload)

    def set_webhook(self, url: str, secret_token: str, *, drop_pending_updates: bool = False) -> Any:
        return self.call(
            "setWebhook",
            {
                "url": url,
                "secret_token": secret_token,
                "allowed_updates": ["message", "callback_query"],
                "drop_pending_updates": drop_pending_updates,
            },
        )
