"""/horas y /cobros (S5): cargar horas de un proyecto y ver qué hay para cobrar, desde el celular."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from apps.bot.hoy_text import linea_cobrar
from apps.bot.router import Context, router
from apps.estudio import negocio
from apps.estudio.hoy import cobros_pendientes
from apps.estudio.models import Proyecto

USO_HORAS = "Uso: /horas <proyecto_id> <horas> [nota]\nEj: /horas 3 2,5 armé el home\n(horas: mayor que 0 y hasta 24)"


def _esc(texto: str) -> str:
    for ch in "_*`[":
        texto = texto.replace(ch, "\\" + ch)
    return texto


def _horas(raw: str) -> Decimal | None:
    raw = raw.replace(",", ".")
    if not raw.replace(".", "", 1).isdigit() or not raw.isascii():
        return None
    try:
        valor = Decimal(raw)
    except InvalidOperation:
        return None
    return valor if Decimal(0) < valor <= 24 else None


@router.command("horas", "Cargar horas: /horas <proyecto_id> <horas> [nota]")
def horas(ctx: Context) -> None:
    partes = ctx.args.split(None, 2)
    if len(partes) < 2 or not partes[0].isdigit():
        ctx.reply(USO_HORAS)
        return
    valor = _horas(partes[1])
    if valor is None:
        ctx.reply(USO_HORAS)
        return
    proyecto = Proyecto.objects.filter(pk=int(partes[0])).first()
    if proyecto is None:
        ctx.reply(f"No encontré el proyecto {partes[0]}. {USO_HORAS}")
        return
    negocio.registrar_horas(proyecto, valor, partes[2] if len(partes) > 2 else "")
    total = negocio.resumen_proyecto(proyecto)["horas"].normalize()
    ctx.reply(f"⏱ {valor.normalize():f} h en {_esc(proyecto.nombre)} (total {total:f} h)")


@router.command("cobros", "Cobros vencidos, de hoy y de los próximos 7 días")
def cobros(ctx: Context) -> None:
    items = cobros_pendientes()
    if not items:
        ctx.reply("Sin cobros pendientes. 👌")
        return
    ctx.reply("💰 *Cobros*\n" + "\n".join(linea_cobrar(i) for i in items[:20]))
