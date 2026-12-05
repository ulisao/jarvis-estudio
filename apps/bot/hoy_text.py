"""Texto de `/hoy` y de la sección "hoy" del brief (S4): formatea `apps.estudio.hoy.resumen_hoy`.

La lógica (qué publicar, a quién responder…) vive en `apps.estudio.hoy`; acá solo se arma Markdown
legacy de Telegram, con todo texto libre pasado por `escape_md`. Los ítems enlazan a la ficha del
panel con `settings.PANEL_BASE_URL` (siempre definido; por defecto `PUBLIC_BASE_URL`).
"""

from __future__ import annotations

from datetime import datetime

from django.conf import settings

from apps.estudio import hoy as hoy_srv

from .brief import WEEKDAYS, escape_md
from .telegram_api import MAX_TEXT
from .text import clip

MAX_ITEMS = 8
VACIO = {
    "publicar": "Nada para publicar hoy.",
    "responder": "Nadie esperando respuesta.",
    "tareas": "Sin tareas ni compromisos para hoy.",
    "cobrar": "Sin cobros pendientes.",
}


def _link(titulo: str, url: str) -> str:
    return f"[{escape_md(titulo)}]({settings.PANEL_BASE_URL}{url})"


def _edad(horas: int) -> str:
    return f"{horas} h" if horas < 48 else f"{horas // 24} d"


def linea_publicar(p: dict) -> str:
    estado = ["con archivos" if p["tiene_archivos"] else "sin archivos", "con caption" if p["tiene_caption"] else "sin caption"]
    if p["enviada"]:
        estado.append("enviada")
    return f"• {p['hora']:%H:%M} {_link(p['titulo'], p['url'])} · {', '.join(estado)}"


def linea_responder(r: dict) -> str:
    return f"• {r['tipo']} {_link(r['titulo'], r['url'])} · hace {_edad(r['edad_horas'])}"


def linea_tarea(t: dict) -> str:
    marca = " · vencida" if t["vencida"] else ""
    hora = f"{t['hora']:%H:%M} " if t.get("hora") else ""
    return f"• {hora}{_link(t['titulo'], t['url'])}{marca}"


def linea_cobrar(c: dict) -> str:
    return f"• {_link(c['titulo'], c['url'])}" + (f" · {escape_md(c['detalle'])}" if c.get("detalle") else "") + (
        " · vencido" if c.get("vencido") else "")


def seccion(titulo: str, items: list[dict], linea, vacio: str, maximo: int = MAX_ITEMS) -> str:
    cuerpo = [linea(i) for i in items[:maximo]]
    if len(items) > maximo:
        cuerpo.append(f"… y {len(items) - maximo} más")
    return f"{titulo}\n" + ("\n".join(cuerpo) if cuerpo else vacio)


def seccion_publicar(res: dict, maximo: int = MAX_ITEMS) -> str:
    return seccion("📣 *Publicar hoy*", res["publicar"], linea_publicar, VACIO["publicar"], maximo)


def seccion_responder(res: dict, maximo: int = MAX_ITEMS) -> str:
    return seccion("💬 *A quién responder*", res["responder"], linea_responder, VACIO["responder"], maximo)


def seccion_brief(ahora: datetime, maximo: int = 5) -> str:
    """Publicar + responder + cobros vencidos (una línea por cobro) para el brief; vacío si no hay nada."""
    res = hoy_srv.resumen_hoy(ahora)
    vencidos = [c for c in res["cobrar"] if c.get("vencido")]
    if not res["publicar"] and not res["responder"] and not vencidos:
        return ""
    partes = []
    if res["publicar"]:
        partes.append(seccion_publicar(res, maximo))
    if res["responder"]:
        partes.append(seccion_responder(res, maximo))
    if vencidos:
        partes.append(seccion("💰 *Cobros vencidos*", vencidos, linea_cobrar, VACIO["cobrar"], maximo))
    return "\n\n".join(partes)


def texto_hoy(res: dict) -> str:
    fecha = res["fecha"]
    n = res["numeros"]
    ingresos = " · ".join(f"{t:,.0f} {m}".replace(",", ".") for m, t in n["ingresos_mes"].items() if t) or "sin ingresos"
    partes = [
        f"☀️ *Hoy* — {WEEKDAYS[fecha.weekday()]} {fecha:%d/%m}",
        seccion_publicar(res),
        seccion_responder(res),
        seccion("✅ *Tareas*", res["tareas"], linea_tarea, VACIO["tareas"]),
        seccion("💰 *Cobrar*", res["cobrar"], linea_cobrar, VACIO["cobrar"]),
        f"📊 Semana: {n['leads_semana']} leads · {n['consultas_semana']} consultas · mes: {escape_md(ingresos)}",
    ]
    return clip("\n\n".join(partes), MAX_TEXT)
