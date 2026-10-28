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
from django.core.cache import cache
from django.utils import timezone

from core import costs
from core.contracts import BudgetExceeded, registry
from core.costs.models import ApiCost

from .instagram import instagram_url
from .models import Consulta, Estado

log = logging.getLogger(__name__)

# Concepto con el que `apps.llm` registra en `core.costs` cada llamada a Sonnet por un plan.
CONCEPTO_PLAN = "work_plan"
_DOS_DIAS = 2 * 86400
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


def _planes_pagados_hoy() -> int:
    """Llamadas a Sonnet por planes registradas hoy (día de Córdoba), se hayan publicado o no."""
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return ApiCost.objects.filter(
        concepto=CONCEPTO_PLAN, fecha__gte=inicio, fecha__lt=inicio + timedelta(days=1)
    ).count()


def _reservar_plan_del_dia() -> bool:
    """Reserva un lugar del tope diario ANTES de llamar a Sonnet.

    `cache.incr` es atómico en Redis: dos workers no pasan el chequeo a la vez y una falla
    después de pagar (Notion caído) también gasta su lugar. Si la clave no existe (día nuevo o
    Redis reiniciado) el contador arranca de lo ya cobrado hoy en `core.costs`."""
    key = f"consultas:planes:{timezone.localdate().isoformat()}"
    cache.add(key, _planes_pagados_hoy(), timeout=_DOS_DIAS)
    try:
        usados = cache.incr(key)
    except ValueError:  # expiró entre add e incr
        usados = _planes_pagados_hoy() + 1
        cache.set(key, usados, timeout=_DOS_DIAS)
    return usados <= settings.PLANES_MAX_POR_DIA


def _primer_aviso_del_dia(tipo: str) -> bool:
    """True solo la primera vez en el día (Córdoba): el spam no llena Telegram de avisos de tope."""
    return cache.add(f"consultas:aviso:{tipo}:{timezone.localdate().isoformat()}", 1, timeout=_DOS_DIAS)


ANONIMIZADA = "(anonimizada)"


@shared_task(name="apps.consultas.tasks.anonimizar_consultas_viejas")
def anonimizar_consultas_viejas() -> int:
    """Borra los datos personales de las consultas con más de `CONSULTAS_RETENCION_DIAS` días
    (0 = nunca): nombre, contacto, detalle, horario, Instagram e `ip_hash`. Queda lo del negocio
    (rubro, necesidad, fechas, estado, plan) para estadísticas. Devuelve cuántas tocó."""
    dias = int(getattr(settings, "CONSULTAS_RETENCION_DIAS", 0) or 0)
    if dias <= 0:
        return 0
    limite = timezone.now() - timedelta(days=dias)
    n = (
        Consulta.objects.filter(recibida__lt=limite)
        .exclude(nombre=ANONIMIZADA)
        .update(nombre=ANONIMIZADA, contacto="", detalle="", horario="", instagram="", ip_hash="")
    )
    if n:
        log.info("consultas: %s anonimizada(s) (más de %s días)", n, dias)
    return n


def _fallar(c: Consulta, motivo: str, aviso: str, *, regenerar: bool, avisar: bool = True) -> None:
    c.plan_error = motivo[:500]
    if c.estado in (Estado.NUEVA, Estado.PLAN_LISTO, Estado.PLAN_FALLIDO):
        c.estado = Estado.PLAN_FALLIDO
    c.save(update_fields=["plan_error", "estado"])
    if avisar:
        _enviar(aviso)


# Sonnet con 16000 tokens sin streaming puede tardar varios minutos: el límite global (300 s) lo cortaría.
@shared_task(name="apps.consultas.tasks.procesar_consulta", soft_time_limit=900, time_limit=960)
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
    # Topes antes de gastar: el endpoint es público. `regenerar` lo pide Ulises: siempre avisa.
    tope_mes = costs.to_usd(settings.PLANES_TOPE_MENSUAL_USD)
    if costs.month_total_for(CONCEPTO_PLAN) >= tope_mes:
        _fallar(
            c,
            "Tope mensual de planes alcanzado",
            f"⏸️ Tope mensual de planes (US$ {tope_mes:.2f}) alcanzado: no generé el plan de {ref}.",
            regenerar=regenerar,
            avisar=regenerar or _primer_aviso_del_dia("tope_mensual"),
        )
        return
    if not _reservar_plan_del_dia():
        _fallar(
            c,
            "Tope diario de planes alcanzado",
            f"⏸️ Tope diario de planes ({settings.PLANES_MAX_POR_DIA}) alcanzado: "
            f"no generé el plan de {ref}.",
            regenerar=regenerar,
            avisar=regenerar or _primer_aviso_del_dia("tope_diario"),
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
    lineas = [f"{cabecera}: {esc(plan.titulo)}", url, f"💵 US$ {c.plan_usd}"]
    if plan.revisar:
        lineas.append("⚠️ Revisá los prompts antes de copiarlos: traen comandos, instalaciones o links.")
    _enviar("\n".join(lineas))
