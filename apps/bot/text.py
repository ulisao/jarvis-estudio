"""Ayudas de texto para respuestas del bot (1.T3): límite de 4096 de Telegram."""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from .brief import local_tz
from .telegram_api import MAX_TEXT

ELLIPSIS = "…"


def clip(text: str, limit: int = MAX_TEXT) -> str:
    """Corta `text` a `limit` caracteres terminando en "…"."""
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + ELLIPSIS


def join_blocks(
    head: str, blocks: Iterable[str], total: int | None = None, sep: str = "\n\n", limit: int = MAX_TEXT
) -> str:
    """`head` + tantos `blocks` como entren en `limit`; si sobran, cierra con
    "… y N más". `total` es la cantidad real de bloques (por si `blocks` es un iterador)."""
    blocks = list(blocks)
    total = len(blocks) if total is None else total
    out = head
    shown = 0
    for block in blocks:
        rest = total - shown - 1
        tail = f"{sep}{ELLIPSIS} y {rest} más" if rest else ""
        candidate = f"{out}{sep}{block}"
        if len(candidate) + len(tail) > limit:
            break
        out = candidate
        shown += 1
    if shown < total:
        out += f"{sep}{ELLIPSIS} y {total - shown} más"
    return clip(out, limit)


def local_dt(dt: datetime | None, fmt: str = "%d/%m %H:%M") -> str:
    return dt.astimezone(local_tz()).strftime(fmt) if dt else ""
