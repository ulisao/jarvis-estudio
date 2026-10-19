"""Textos y parseo de /ig (5.T1): análisis de la estética de Instagram de un lead.

Lo usan `handlers/commands_ig.py` (parseo y avisos) y `tasks.analyze_instagram`
(resultado). Todo es solo para Ulises.
"""

from __future__ import annotations

import colorsys

from core.contracts.ports import (
    BudgetExceeded,
    InstagramNotFound,
    InstagramPrivate,
    InvalidInstagramUsername,
    normalize_instagram_username,
)
from core.contracts.types import BrandProfile

from .brief import escape_md
from .text import clip

md = escape_md

PREFIX = "ig:"
CANCEL = "ig:no"
ESTIMATE_TEXT = "~USD 0,03"

USAGE = (
    "Uso: /ig <lead> @usuario\n"
    "<lead> es el id (12 o #12) o parte del nombre; el usuario puede ser @usuario o la URL de "
    "instagram.com. Ej.: /ig 12 @ferreteria.lopez"
)
BAD_USERNAME = (
    "«{raw}» no parece un usuario de Instagram (letras, números, \".\" y \"_\", hasta 30). "
    "No se gastó nada.\n\n" + USAGE
)
BUDGET_TEXT = "💸 Sin presupuesto este mes: no pude analizar @{user}. El usuario quedó guardado en el lead."
PRIVATE_TEXT = "🔒 @{user} es una cuenta privada: no puedo ver sus fotos. El usuario quedó guardado en el lead."
NOT_FOUND_TEXT = "🤷 No encontré la cuenta @{user} en Instagram. Revisá el usuario y probá de nuevo con /ig."
GENERIC_IG_TEXT = "⚠️ No pude leer @{user} de Instagram ahora. El usuario quedó guardado; probá de nuevo en un rato."
LLM_TEXT = "⚠️ Traje las fotos de @{user} pero falló el análisis. El usuario quedó guardado; probá de nuevo en un rato."
PHOTOS_SAVE_FAILED = "(no pude guardar las fotos para la landing)"


def parse_args(args: str) -> tuple[str, str] | None:
    """`"Ferretería López @ferre"` -> `("Ferretería López", "@ferre")`; el último token es
    el usuario. `None` si falta el lead o el usuario."""
    tokens = (args or "").split()
    if len(tokens) < 2:
        return None
    return " ".join(tokens[:-1]), tokens[-1]


def username(raw: str) -> str:
    """Normaliza o lanza `InvalidInstagramUsername`."""
    return normalize_instagram_username(raw)


def bad_username_text(raw: str) -> str:
    return BAD_USERNAME.format(raw=md(clip(raw, 60)))


def cb(action: str, lead_id: int, user: str) -> str:
    """`ig:pick:<lead_id>:<usuario>` (el usuario ya normalizado: ≤ 30 chars)."""
    return f"{PREFIX}{action}:{lead_id}:{user}"


def parse_cb(data: str) -> tuple[str, int, str] | None:
    parts = data.split(":")
    if len(parts) != 4 or parts[0] != "ig" or parts[1] != "pick":
        return None
    try:
        lead_id = int(parts[2])
        user = normalize_instagram_username(parts[3])
    except (ValueError, InvalidInstagramUsername):
        return None
    return parts[1], lead_id, user


def lock_key(lead_id: int, user: str) -> str:
    return f"bot:ig:lock:{lead_id}:{user}"


def working_text(user: str, lead_name: str) -> str:
    return f"📸 Analizando @{md(user)} para {md(lead_name)}… ({ESTIMATE_TEXT})"


def color_square(hex_color: str) -> str:
    """Emoji cuadrado aproximado para `#RRGGBB`."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    if light >= 0.9:
        return "⬜"
    if light <= 0.12:
        return "⬛"
    if sat < 0.15:
        return "⬜" if light > 0.55 else "⬛"
    deg = hue * 360
    if 15 <= deg < 45 and light < 0.4:
        return "🟫"
    if deg < 15 or deg >= 345:
        return "🟥"
    if deg < 40:
        return "🟧"
    if deg < 70:
        return "🟨"
    if deg < 170:
        return "🟩"
    if deg < 265:
        return "🟦"
    return "🟪"


def result_text(
    user: str, lead_id: int, lead_name: str, perfil: BrandProfile, photos_saved: bool = True
) -> str:
    lines = [f"📸 Perfil de marca de *{md(lead_name)}* (@{md(user)})"]
    if perfil.paleta:
        lines.append("🎨 Paleta: " + " ".join(f"{color_square(c)} `{c}`" for c in perfil.paleta))
    if perfil.tono:
        lines.append(f"🗣 Tono: {md(perfil.tono)}")
    if perfil.estilo_fotos:
        lines.append(f"📷 Estilo de fotos: {md(perfil.estilo_fotos)}")
    if perfil.destacados:
        lines.append("⭐ Destacados: " + ", ".join(md(d) for d in perfil.destacados))
    n = len(perfil.fotos_utiles)
    if n > 0:
        lines.append(f"📸 {n} foto sirve para la landing" if n == 1 else f"📸 {n} fotos sirven para la landing")
    if not photos_saved:
        lines.append(PHOTOS_SAVE_FAILED)
    lines.append("")
    lines.append(f"Para armar la landing con esta estética: /armar landing {lead_id}")
    return "\n".join(lines)


def error_text(user: str, exc: BaseException, llm: bool = False) -> str:
    """Mensaje amable (sin detalles de la excepción: podrían incluir secretos)."""
    u = md(user)
    if isinstance(exc, BudgetExceeded):
        return BUDGET_TEXT.format(user=u)
    if isinstance(exc, InstagramPrivate):
        return PRIVATE_TEXT.format(user=u)
    if isinstance(exc, InstagramNotFound):
        return NOT_FOUND_TEXT.format(user=u)
    if llm:
        return LLM_TEXT.format(user=u)
    return GENERIC_IG_TEXT.format(user=u)
