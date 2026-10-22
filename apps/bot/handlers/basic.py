"""Comandos básicos: /start y /help (lista lo registrado)."""

from __future__ import annotations

from apps.bot.router import Context, router


@router.command("start", "Saludo")
def start(ctx: Context) -> None:
    ctx.reply("Hola Ulises, Ulisao está en línea. /help para ver comandos.")


@router.command("help", "Lista de comandos")
def help_(ctx: Context) -> None:
    lines = [
        f"/{name} — {cmd.description}" if cmd.description else f"/{name}"
        for name, cmd in sorted(router.active_commands().items())
    ]
    ctx.reply("Comandos:\n" + "\n".join(lines))
