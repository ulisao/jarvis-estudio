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


# --- Avisos en el panel (2026-12) -----------------------------------------------------------


def _botones_json(buttons: ButtonRows | None) -> list:
    filas = []
    for fila in buttons or []:
        filas.append([
            {"text": b.text, **({"callback_data": b.callback_data} if b.callback_data else {"url": b.url})}
            for b in fila
        ])
    return filas


class PanelNotifier:
    """Guarda cada mensaje como `Aviso` para el panel. Con `AVISOS_TELEGRAM=true` además lo manda
    por Telegram (si Telegram falla, el aviso igual queda en el panel)."""

    def __init__(self, telegram: "TelegramNotifier | None" = None) -> None:
        self._telegram = telegram

    def _tg(self):
        if not getattr(settings, "AVISOS_TELEGRAM", False):
            return None
        if self._telegram is None:
            self._telegram = TelegramNotifier()
        return self._telegram

    def send(self, text: str, buttons: ButtonRows | None = None) -> SentMessage:
        from .models import Aviso

        aviso = Aviso.objects.create(texto=text, botones=_botones_json(buttons))
        tg = self._tg()
        if tg is not None:
            try:
                tg.send(text, buttons)
            except Exception:
                import logging

                logging.getLogger(__name__).exception("avisos: Telegram falló, queda en el panel")
        return SentMessage(aviso.pk, text, buttons)

    def send_media(self, items: list[MediaItem]) -> list[SentMessage]:
        from .models import Aviso

        aviso = Aviso.objects.create(archivos=[{"path": i.path, "name": i.name, "kind": i.kind} for i in items])
        tg = self._tg()
        if tg is not None:
            try:
                tg.send_media(items)
            except Exception:
                import logging

                logging.getLogger(__name__).exception("avisos: Telegram falló, queda en el panel")
        return [SentMessage(aviso.pk, "", None, list(items))]
