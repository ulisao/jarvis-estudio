"""Tarea Celery de las consultas: aviso por Telegram + plan de trabajo (Sonnet -> Notion).

Todo el texto del cliente es dato no confiable: en el mensaje a Telegram (parse_mode Markdown)
se escapa para que no pueda inyectar formato ni links.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from decimal import Decimal

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from core.contracts import BudgetExceeded, registry

from .instagram import instagram_url
from .models import Consulta, Estado

log = logging.getLogger(__name__)

DETALLE_AVISO_MAX = 500
_MD_ESPECIALES = re.compile(r"([\\_*`\[])")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def esc(texto: str, *, una_linea: bool = True, max_len: int | None = None) -> str:
    """Texto del cliente seguro para Markdown de Telegram (escapa `\\ _ * ` [`)."""
    texto = _CONTROL.sub("", str(texto or "")).strip()
    if una_linea:
        texto = " ".join(texto.split())
    if max_len is not None and len(texto) > max_len:
        texto = texto[:max_len].rstrip() + "…"
    return _MD_ESPECIALES.sub(r"\\\1", texto)


def _enviar(texto: str) -> None:
    try:
        registry.get_notifier().send(texto)
    except Exception:
        log.exception("consultas: no se pudo avisar por Telegram")


def resumen_nueva(c: Consulta) -> str:
    lineas = [
        "📩 Consulta nueva de la web",
        f"👤 {esc(c.nombre)}" + (f" ({esc(c.negocio)})" if c.negocio else ""),
        f"🎯 Necesita: {esc(c.get_necesidad_display())}",
        f"📞 {esc(c.contacto)}",
    ]
    if c.horario:
        lineas.append(f"🕒 {esc(c.horario)}")
    if c.detalle:
        lineas.append(f"📝 {esc(c.detalle, una_linea=False, max_len=DETALLE_AVISO_MAX)}")
    if c.instagram:
        lineas.append(f"📸 Instagram: {esc(instagram_url(c.instagram))}")
    origen = " · ".join(x for x in (esc(c.canal), esc(c.pagina)) if x)
    if origen:
        lineas.append(f"🔗 {origen}")
    return "\n".join(lineas)


def _planes_hoy() -> int:
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return Consulta.objects.filter(
        plan_generado__gte=inicio, plan_generado__lt=inicio + timedelta(days=1)
    ).count()


def _fallar(c: Consulta, motivo: str, aviso: str, *, regenerar: bool) -> None:
    c.plan_error = motivo[:500]
    if c.estado in (Estado.NUEVA, Estado.PLAN_LISTO, Estado.PLAN_FALLIDO):
        c.estado = Estado.PLAN_FALLIDO
    c.save(update_fields=["plan_error", "estado"])
    _enviar(aviso)


@shared_task(name="apps.consultas.tasks.procesar_consulta")
def procesar_consulta(consulta_id: int, regenerar: bool = False) -> None:
    """Avisa la consulta y genera el plan. Idempotente: solo procesa consultas `nueva`
    (salvo `regenerar=True`, que rehace el plan sin volver a avisar la consulta)."""
    try:
        c = Consulta.objects.get(pk=consulta_id)
    except Consulta.DoesNotExist:
        log.warning("procesar_consulta: la consulta %s no existe", consulta_id)
        return
    if not regenerar:
        if c.estado != Estado.NUEVA:
            return
        _enviar(resumen_nueva(c))

    ref = f"{esc(c.nombre)}" + (f" ({esc(c.negocio)})" if c.negocio else "")
    if _planes_hoy() >= settings.PLANES_MAX_POR_DIA:
        _fallar(
            c,
            "Tope diario de planes alcanzado",
            f"⏸️ Tope diario de planes ({settings.PLANES_MAX_POR_DIA}) alcanzado: "
            f"no generé el plan de {ref}.",
            regenerar=regenerar,
        )
        return

    consulta = {
        "nombre": c.nombre,
        "negocio": c.negocio,
        "necesidad": c.necesidad,
        "detalle": c.detalle,
        "contacto": c.contacto,
        "horario": c.horario,
        "instagram": c.instagram,
        "canal": c.canal,
        "pagina": c.pagina,
        "creado": c.creado_cliente.isoformat() if c.creado_cliente else "",
    }
    try:
        plan = registry.get_llm_client().generate_work_plan(consulta)
        url = registry.get_work_plan_writer().publish(
            plan.titulo,
            plan.markdown,
            propiedades={
                "Nombre": c.nombre,
                "Negocio": c.negocio,
                "Necesidad": c.necesidad,
                "Contacto": c.contacto,
                "Canal": c.canal,
                "Instagram": instagram_url(c.instagram),
                "Estado": "incompleto" if plan.truncado else "nuevo",
            },
        )
    except BudgetExceeded:
        _fallar(
            c,
            "Sin presupuesto de Sonnet",
            f"⚠️ Sin presupuesto de Sonnet: no generé el plan de {ref}.",
            regenerar=regenerar,
        )
        return
    except Exception as exc:
        log.exception("procesar_consulta: falló el plan de la consulta %s", c.pk)
        _fallar(
            c,
            f"{type(exc).__name__}: {exc}",
            f"⚠️ No pude generar el plan de {ref}: {esc(type(exc).__name__)}.",
            regenerar=regenerar,
        )
        return

    c.plan_url = url
    c.plan_usd = Decimal(str(plan.usd or 0))
    c.plan_generado = timezone.now()
    c.plan_error = ""
    if c.estado in (Estado.NUEVA, Estado.PLAN_LISTO, Estado.PLAN_FALLIDO):
        c.estado = Estado.PLAN_LISTO
    c.save(update_fields=["plan_url", "plan_usd", "plan_generado", "plan_error", "estado"])
    cabecera = "⚠️ plan incompleto (se cortó por largo; regeneralo desde el admin)" if plan.truncado else "✅ Plan listo"
    _enviar(f"{cabecera}: {esc(plan.titulo)}\n{url}\n💵 US$ {c.plan_usd}")
