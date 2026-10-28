"""Ayudas de texto para respuestas del bot (1.T3): límite de 4096 de Telegram."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Iterable

from .brief import local_tz
from .telegram_api import MAX_TEXT

ELLIPSIS = "…"
LINK_OMITIDO = "[link omitido]"
_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)


def bloque_de_datos(datos: dict[str, Any]) -> str:
    """`datos` como JSON dentro de `<datos>` para un prompt: lo que viene de la agenda, Notion o
    Google Maps lo escribe cualquiera (dato, no instrucciones). `<` y `>` van escapados, así que
    ningún texto puede cerrar el bloque."""
    data = json.dumps(datos, ensure_ascii=False, indent=1).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"<datos>\n{data}\n</datos>"


def sin_links(text: str) -> str:
    """Saca las URLs de lo que escribió el LLM: Telegram las vuelve tocables aunque no haya Markdown."""
    return _URL.sub(LINK_OMITIDO, str(text or ""))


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
