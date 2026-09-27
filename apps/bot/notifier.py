"""Implementación real del puerto `Notifier` (Telegram, solo al owner).

Registrar en `JARVIS_PORTS`: `"notifier": "apps.bot.notifier.TelegramNotifier"`.
"""

from __future__ import annotations

from django.conf import settings

from core.contracts.types import Button, ButtonRows, SentMessage

from .telegram_api import OwnerBot, call_redirect_url, phone_digits
from .voice_alerts import normalize_urgent

# Prefijo del callback de "Lo llamo después" (lo atiende 2.T1): `llamar_despues:<digitos>`.
CALL_LATER_PREFIX = "llamar_despues:"


class TelegramNotifier:
    """`send` es silencioso (`disable_notification=True`); `send_urgent` suena.

    Telegram no acepta `tel:` en botones inline: el número va en el texto (Telegram lo
    hace tocable) y el botón "Llamar" apunta a `PUBLIC_BASE_URL/tg/llamar/+<dígitos>`,
    una página propia que abre `tel:`. Sin `PUBLIC_BASE_URL` https, no hay botón Llamar.
    """

    def __init__(self, bot: OwnerBot | None = None, public_base_url: str | None = None) -> None:
        self.bot = bot or OwnerBot()
        self._public_base_url = public_base_url

    @property
    def public_base_url(self) -> str:
        if self._public_base_url is not None:
            return self._public_base_url
        return settings.PUBLIC_BASE_URL or ""

    def send(self, text: str, buttons: ButtonRows | None = None) -> SentMessage:
        result = self.bot.send_message(
            text, buttons, silent=True, public_base_url=self.public_base_url
        )
        return SentMessage(int(result["message_id"]), text, buttons)

    def send_urgent(self, text: str, call_link: str | None = None) -> SentMessage:
        """Texto normalizado con `voice_alerts.normalize_urgent` (prefijo 🔴 y línea 📞,
        sin duplicarlos si ya vienen, p. ej. de `format_urgent`)."""
        buttons = self.urgent_buttons(call_link)
        body = normalize_urgent(text, call_link)
        result = self.bot.send_message(
            body, buttons, silent=False, public_base_url=self.public_base_url
        )
        return SentMessage(int(result["message_id"]), body, buttons, urgent=True, call_link=call_link)

    def urgent_buttons(self, call_link: str | None) -> ButtonRows | None:
        """Llamar · WhatsApp / Lo llamo después, según lo que se pueda armar."""
        if not call_link:
            return None
        if not call_link.lower().startswith("tel:"):
            return [[Button("Abrir", url=call_link)]]
        digits = phone_digits(call_link)
        if not digits:
            return None
        first_row: list[Button] = []
        redirect = call_redirect_url(digits, self.public_base_url)
        if redirect:
            first_row.append(Button("📞 Llamar", url=redirect))
        first_row.append(Button("💬 WhatsApp", url=f"https://wa.me/{digits}"))
        return [first_row, [Button("⏰ Lo llamo después", callback_data=f"{CALL_LATER_PREFIX}{digits}")]]
