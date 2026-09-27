"""Interfaz Notifier: reexporta el contrato de `core.contracts`.

    from core.notify import get_notifier, Button
    get_notifier().send("Hola", buttons=[[Button("OK", callback_data="ok")]])
"""

from core.contracts.ports import Notifier
from core.contracts.registry import get_notifier
from core.contracts.types import Button, ButtonRows, SentMessage

__all__ = ["Button", "ButtonRows", "Notifier", "SentMessage", "get_notifier"]
