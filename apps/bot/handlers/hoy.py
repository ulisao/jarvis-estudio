"""/hoy (S4): qué publicar, a quién responder, tareas y cobros en un solo mensaje."""

from __future__ import annotations

from apps.bot.hoy_text import texto_hoy
from apps.bot.router import Context, router
from apps.estudio.hoy import resumen_hoy


@router.command("hoy", "Qué publicar, a quién responder y qué hacer hoy")
def hoy(ctx: Context) -> None:
    ctx.reply(texto_hoy(resumen_hoy()))
