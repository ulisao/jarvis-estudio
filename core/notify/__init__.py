"""Interfaz Notifier: reexporta el contrato de `core.contracts`.

    from core.notify import get_notifier, Button, escape_md
    get_notifier().send("Hola", buttons=[[Button("OK", callback_data="ok")]])

El notifier real manda con `parse_mode` Markdown (legacy de Telegram): todo texto que venga de
afuera (lo que dice quien llama, nombres de comercios) va con `escape_md`, o mete links y formato.
"""

from typing import Any

from core.contracts.ports import Notifier
from core.contracts.registry import get_notifier
from core.contracts.types import Button, ButtonRows, SentMessage

_MD_SPECIAL = ("\\", "_", "*", "`", "[")


def escape_md(text: Any) -> str:
    """Escapa texto libre para Markdown legacy de Telegram (fuera de entidades)."""
    out = str(text or "")
    for ch in _MD_SPECIAL:
        out = out.replace(ch, "\\" + ch)
    return out


__all__ = ["Button", "ButtonRows", "Notifier", "SentMessage", "escape_md", "get_notifier"]
