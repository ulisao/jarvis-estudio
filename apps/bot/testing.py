"""Ayudas para tests de handlers (1.T2, 1.T3, 2.T1, ...): bot falso y updates armados.

    from apps.bot.testing import FakeOwnerBot, command_update, callback_update
    bot = FakeOwnerBot()
    router.dispatch(command_update("/pendientes"), bot=bot)
    assert "Ferretería" in bot.sent[-1]["text"]
"""

from __future__ import annotations

import itertools
from typing import Any

from django.conf import settings

from core.contracts.types import ButtonRows

_ids = itertools.count(1000)


class FakeOwnerBot:
    """Misma interfaz que `OwnerBot` (lo que usa `Context`), guarda todo en listas."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.edited: list[dict[str, Any]] = []
        self.answered: list[dict[str, Any]] = []

    def send_message(self, text: str, buttons: ButtonRows | None = None, *, silent: bool = True, **_: Any):
        msg = {"message_id": next(_ids), "text": text, "buttons": buttons, "silent": silent}
        self.sent.append(msg)
        return msg

    def edit_message_text(self, message_id: int, text: str, buttons: ButtonRows | None = None, *, plain: bool = False):
        edit = {"message_id": message_id, "text": text, "buttons": buttons}
        if plain:  # sin parse_mode (ver `OwnerBot.edit_message_text`)
            edit["plain"] = True
        self.edited.append(edit)
        return True

    def answer_callback_query(self, callback_query_id: str, text: str | None = None):
        self.answered.append({"callback_query_id": callback_query_id, "text": text})
        return True


def _chat(chat_id: int | str | None) -> int:
    return int(chat_id if chat_id is not None else settings.TELEGRAM_OWNER_CHAT_ID)


def message_update(text: str = "", chat_id: int | str | None = None, **message: Any) -> dict[str, Any]:
    """Update con un `message` (por defecto del owner). Extras: `voice={...}`, etc."""
    cid = _chat(chat_id)
    msg: dict[str, Any] = {
        "message_id": next(_ids),
        "date": 0,
        "chat": {"id": cid, "type": "private"},
        "from": {"id": cid, "is_bot": False, "first_name": "Test"},
    }
    if text:
        msg["text"] = text
    msg.update(message)
    return {"update_id": next(_ids), "message": msg}


command_update = message_update


def callback_update(
    data: str,
    chat_id: int | str | None = None,
    message_id: int = 1,
    text: str = "",
    buttons: ButtonRows | None = None,
    date: int = 0,
) -> dict[str, Any]:
    """Update de un botón tocado. `buttons` arma el `reply_markup` del mensaje original
    (como lo manda Telegram en `callback_query.message`)."""
    from .telegram_api import keyboard_to_json

    cid = _chat(chat_id)
    message: dict[str, Any] = {"message_id": message_id, "date": date, "chat": {"id": cid, "type": "private"}, "text": text}
    markup = keyboard_to_json(buttons)
    if markup:
        message["reply_markup"] = markup
    return {
        "update_id": next(_ids),
        "callback_query": {
            "id": str(next(_ids)),
            "from": {"id": cid, "is_bot": False, "first_name": "Test"},
            "data": data,
            "message": message,
        },
    }
