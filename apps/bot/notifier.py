"""Implementación real del puerto `Notifier` (Telegram, solo al owner).

Registrar en `JARVIS_PORTS`: `"notifier": "apps.bot.notifier.TelegramNotifier"`.
"""

from __future__ import annotations

from django.conf import settings

from core.contracts.types import ButtonRows, MediaItem, SentMessage, chunk_media

from .telegram_api import OwnerBot


class TelegramNotifier:
    """`send` es silencioso (`disable_notification=True`)."""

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

    def send_media(self, items: list[MediaItem]) -> list[SentMessage]:
        enviados = []
        for grupo in chunk_media(items):
            result = self.bot.send_media(grupo, silent=True)
            primero = result[0] if isinstance(result, list) else result
            enviados.append(SentMessage(int(primero["message_id"]), "", None, list(grupo)))
        return enviados
