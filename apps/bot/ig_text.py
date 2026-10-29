"""Textos y parseo de /ig (5.T1; leads-ig): el Instagram de un lead.

Lo usan `handlers/commands_ig.py` (parseo y avisos) y `tasks.analyze_instagram`
(resultado del análisis de estética, con la Fábrica prendida). El resultado de la búsqueda
automática lo arma y lo manda `apps.leads.tasks.texto_instagram`. Todo es solo para Ulises.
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
AUTO = "auto"
ESTIMATE_TEXT = "~USD 0,03"
AUTO_ESTIMATE_TEXT = "~USD 0,01"

USAGE = (
    "Uso: /ig <lead> [@usuario]\n"
    "<lead> es el id (12 o #12) o parte del nombre. Sin usuario lo busco solo (lo que enlaza su web "
    "o Google) y te digo si es el suyo; con @usuario (o la URL de instagram.com) lo cargás a mano. "
    "Ej.: /ig 12 o /ig 12 @ferreteria.lopez"
)
ENCOLAR_FALLO = "⚠️ No pude encolar la búsqueda (¿está Redis/worker?). No se gastó nada; probá de nuevo."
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


def _es_usuario(token: str) -> bool:
    return token.startswith("@") or "instagram.com" in token.lower()


def parse_args(args: str) -> tuple[str, str | None] | None:
    """`"Ferretería López @ferre"` -> `("Ferretería López", "@ferre")`: el último token es el usuario
    si empieza con "@" o es una URL de instagram.com. Sin usuario, `("Ferretería López", None)`
    (búsqueda automática). `None` si falta el lead."""
    tokens = (args or "").split()
    if not tokens:
        return None
    if _es_usuario(tokens[-1]):
        return (" ".join(tokens[:-1]), tokens[-1]) if len(tokens) >= 2 else None
    return " ".join(tokens), None


def username(raw: str) -> str:
    """Normaliza o lanza `InvalidInstagramUsername`."""
    return normalize_instagram_username(raw)


def bad_username_text(raw: str) -> str:
    return BAD_USERNAME.format(raw=md(clip(raw, 60)))


def cb(action: str, lead_id: int, user: str) -> str:
    """`ig:pick:<lead_id>:<usuario>` (el usuario ya normalizado: ≤ 30 chars)."""
    return f"{PREFIX}{action}:{lead_id}:{user}"


def cb_auto(lead_id: int) -> str:
    """`ig:auto:<lead_id>`: buscar solo el Instagram de ese lead."""
    return f"{PREFIX}{AUTO}:{lead_id}"


def parse_cb(data: str) -> tuple[str, int, str | None] | None:
    """`("pick", lead_id, usuario)`, `("auto", lead_id, None)` o `None` si el botón no vale."""
    parts = data.split(":")
    if len(parts) == 3 and parts[0] == "ig" and parts[1] == AUTO:
        try:
            return AUTO, int(parts[2]), None
        except ValueError:
            return None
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


def auto_lock_key(lead_id: int) -> str:
    return f"bot:ig:auto:{lead_id}"


def working_text(user: str, lead_name: str) -> str:
    return f"📸 Analizando @{md(user)} para {md(lead_name)}… ({ESTIMATE_TEXT})"


def auto_working_text(lead_name: str) -> str:
    return f"🔎 Busco el Instagram de {md(lead_name)}… ({AUTO_ESTIMATE_TEXT}). Te aviso cuando lo tenga."


def manual_working_text(user: str, lead_name: str) -> str:
    return f"📸 Cargo @{md(user)} para {md(lead_name)} y bajo su perfil y sus fotos… Te aviso cuando esté."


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
