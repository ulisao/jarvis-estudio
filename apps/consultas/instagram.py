"""Instagram opcional de la consulta. Mismas reglas que `normalizarInstagram` en
`sitio/js/logica.js` (la tabla de casos está duplicada en ambos tests)."""

from __future__ import annotations

import re
import unicodedata

_NINGUNO = {"no", "no tiene", "no tengo", "ninguno", "ninguna", "nada"}
_USUARIO = re.compile(r"[A-Za-z0-9._]{1,30}")
_URL = re.compile(r"(?:https?://)?(?:www\.)?instagram\.com/([^/?#]*)", re.IGNORECASE)


def _norm(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    return sin_tildes.lower()


def normalizar_instagram(texto: object) -> str | None:
    """Usuario sin `@`; `""` si no tiene; `None` si el texto no es un usuario válido."""
    t = str(texto if texto is not None else "").strip()
    if not t or _norm(t) in _NINGUNO:
        return ""
    if m := _URL.match(t):
        t = m.group(1)
    elif t.startswith("@"):
        t = t[1:]
    return t if _USUARIO.fullmatch(t) else None


def instagram_url(usuario: str) -> str:
    return f"https://instagram.com/{usuario}" if usuario else ""
