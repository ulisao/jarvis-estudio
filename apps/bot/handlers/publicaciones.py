"""Publicación del día (S3): botones ✅ Publicada / ⏰ Mañana y los comandos /publicada, /metricas, /publicadas.

No hay estado pendiente en el router, así que "el próximo mensaje es el link" no se implementa:
tras ✅ Publicada se pide `/publicada <id> <link>`.
"""

from __future__ import annotations

import re
from datetime import timedelta

from django.utils import timezone

from apps.bot.router import Context, router
from apps.estudio.models import PiezaContenido

LINK_RE = re.compile(r"^https?://(www\.)?instagram\.com/\S+$", re.I)
USO_PUBLICADA = "Uso: /publicada <id> <link>\nEj: /publicada 12 https://www.instagram.com/p/ABC123/"
CLAVES = ("likes", "guardados", "comentarios", "compartidos", "alcance", "consultas")
USO_METRICAS = (
    "Uso: /metricas <id> likes 40 guardados 5 comentarios 3 compartidos 2 alcance 900 consultas 1\n"
    "(cualquier subconjunto de: " + ", ".join(CLAVES) + "; solo números enteros)"
)


def _esc(texto: str) -> str:
    for ch in "_*`[":
        texto = texto.replace(ch, "\\" + ch)
    return texto


def _pieza(raw: str) -> PiezaContenido | None:
    return PiezaContenido.objects.filter(pk=int(raw)).first() if raw.isdigit() else None


def _fecha(d) -> str:
    return d.strftime("%d/%m") if d else "sin fecha"


def _sin_botones(ctx: Context) -> None:
    try:
        ctx.edit(ctx.text or "…", None, plain=True)
    except Exception:  # el mensaje ya no se puede editar: no es grave
        pass


@router.callback("pub:ok:")
def publicada_boton(ctx: Context) -> None:
    pieza = _pieza(ctx.callback_data.rsplit(":", 1)[-1])
    if pieza is None:
        ctx.reply("No encontré esa pieza (¿la borraste?).")
        return
    pieza.estado = PiezaContenido.Estado.PUBLICADO
    pieza.save(update_fields=["estado"])
    ctx.answer("Marcada como publicada")
    _sin_botones(ctx)
    ctx.reply(f"✅ #{pieza.pk} {_esc(pieza.idea)} quedó publicada. Mandá el link: /publicada {pieza.pk} <link>")


@router.callback("pub:man:")
def manana_boton(ctx: Context) -> None:
    pieza = _pieza(ctx.callback_data.rsplit(":", 1)[-1])
    if pieza is None:
        ctx.reply("No encontré esa pieza (¿la borraste?).")
        return
    if pieza.estado != PiezaContenido.Estado.PROGRAMADO:
        ctx.answer("Ya no está programada")
        return
    # La fecha se mueve un día; se limpia `enviada_telegram` para que mañana se vuelva a mandar.
    pieza.fecha = (pieza.fecha or timezone.localdate()) + timedelta(days=1)
    pieza.enviada_telegram = None
    pieza.save(update_fields=["fecha", "enviada_telegram"])
    ctx.answer("Pasada para mañana")
    _sin_botones(ctx)
    ctx.reply(f"⏰ #{pieza.pk} {_esc(pieza.idea)} pasó al {_fecha(pieza.fecha)}.")


@router.command("publicada", "Marcar publicada con el link: /publicada <id> <link>")
def publicada(ctx: Context) -> None:
    partes = ctx.args.split()
    if len(partes) != 2 or not LINK_RE.match(partes[1]):
        ctx.reply(USO_PUBLICADA)
        return
    pieza = _pieza(partes[0])
    if pieza is None:
        ctx.reply(f"No encontré la pieza {partes[0]}. {USO_PUBLICADA}")
        return
    pieza.estado = PiezaContenido.Estado.PUBLICADO
    pieza.link = partes[1]
    pieza.save(update_fields=["estado", "link"])
    ctx.reply(f"✅ #{pieza.pk} {_esc(pieza.idea)} publicada. Link guardado. Cargá las métricas con /metricas {pieza.pk} …")


@router.command("metricas", "Cargar métricas: /metricas <id> likes 40 guardados 5 …")
def metricas(ctx: Context) -> None:
    partes = ctx.args.split()
    if len(partes) < 3 or len(partes) % 2 == 0:
        ctx.reply(USO_METRICAS)
        return
    valores: dict[str, int] = {}
    for clave, valor in zip(partes[1::2], partes[2::2]):
        clave = clave.lower()
        if clave not in CLAVES or clave in valores or not (valor.isascii() and valor.isdigit()):
            ctx.reply(USO_METRICAS)
            return
        valores[clave] = int(valor)
    pieza = _pieza(partes[0])
    if pieza is None:
        ctx.reply(f"No encontré la pieza {partes[0]}. {USO_METRICAS}")
        return
    for clave, valor in valores.items():
        setattr(pieza, clave, valor)
    pieza.metricas_actualizadas = timezone.now()
    pieza.save(update_fields=[*valores, "metricas_actualizadas"])
    ctx.reply(f"📊 #{pieza.pk} {_esc(pieza.idea)}: puntaje {pieza.puntaje():.1f}")


@router.command("publicadas", "Publicadas sin métricas (las últimas 10)")
def publicadas(ctx: Context) -> None:
    sin = {campo: None for campo in PiezaContenido.METRICAS}
    piezas = list(
        PiezaContenido.objects.filter(estado=PiezaContenido.Estado.PUBLICADO, **{f"{c}__isnull": True for c in sin})
        .order_by("-fecha", "-id")[:10]
    )
    if not piezas:
        ctx.reply("No hay publicadas sin métricas. 👌")
        return
    lineas = [f"#{p.pk} {_esc(p.idea)} — {_fecha(p.fecha)}" for p in piezas]
    ctx.reply("Publicadas sin métricas:\n" + "\n".join(lineas) + "\n\nCargalas con /metricas <id> likes 40 guardados 5 …")
