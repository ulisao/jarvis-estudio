"""Botón "Construir igual" del aviso de dossier (13.T1): `demo:<lead_id>:construir`.

Cuando el dossier dice que un lead necesita una tienda online, la demo no se arma sola (para no
gastar). Este botón la encola **por nombre** con `send_task` (sin importar `apps.leads`) y saca el
botón del mensaje, así no se toca dos veces.
"""

from __future__ import annotations

import logging

from celery import current_app

from apps.bot.router import Context, router

log = logging.getLogger(__name__)

CALLBACK_PREFIX = "demo:"
CONSTRUIR_DEMO_TASK = "apps.leads.tasks.construir_demo"


def parse(data: str) -> int | None:
    partes = (data or "").split(":")
    if len(partes) != 3 or partes[0] + ":" != CALLBACK_PREFIX or partes[2] != "construir":
        return None
    try:
        return int(partes[1])
    except ValueError:
        return None


@router.callback(CALLBACK_PREFIX)
def construir_demo(ctx: Context) -> None:
    lead_id = parse(ctx.callback_data)
    if lead_id is None:
        ctx.answer("Botón inválido")
        return
    current_app.send_task(CONSTRUIR_DEMO_TASK, args=[lead_id])
    ctx.answer("Armando la demo, te la mando cuando esté")
    try:
        ctx.edit("Pediste la demo de la tienda: la estoy armando.", None, plain=True)
    except Exception:  # cosmético: la tarea ya se encoló
        log.exception("no se pudo editar el aviso de la demo")
