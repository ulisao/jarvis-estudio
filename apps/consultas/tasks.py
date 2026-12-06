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
from core.contracts import BudgetExceeded, LLMUnavailable, registry
from core.contracts.types import AVISO_PLAN_REVISAR, AVISO_PLAN_TRUNCADO, WorkPlan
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


# Estados en los que la tarea puede dejar el resultado del plan (los de Ulises no se pisan).
_ESTADOS_DEL_PLAN = (Estado.NUEVA, Estado.PROCESANDO, Estado.PLAN_LISTO, Estado.PLAN_FALLIDO)


def _fallar(c: Consulta, motivo: str, aviso: str, *, regenerar: bool, avisar: bool = True) -> None:
    c.plan_error = motivo[:500]
    if c.estado in _ESTADOS_DEL_PLAN:
        c.estado = Estado.PLAN_FALLIDO
    c.procesando_desde = None
    c.save(update_fields=["plan_error", "estado", "procesando_desde"])
    if avisar:
        _enviar(aviso)


def _plan_guardado(c: Consulta) -> WorkPlan:
    """El plan que ya se pagó (guardado en la consulta), para publicarlo sin volver a llamar a Sonnet."""
    return WorkPlan(
        markdown=c.plan_markdown,
        titulo=c.plan_titulo or f"Plan — {c.negocio or c.nombre}",
        usd=float(c.plan_usd or 0),
        truncado=c.plan_markdown.rstrip().endswith(AVISO_PLAN_TRUNCADO),
        revisar=AVISO_PLAN_REVISAR in c.plan_markdown,
    )


REINTENTO_S = 300  # Anthropic caído o sobrecargado: se reintenta en 5 minutos
REINTENTOS_MAX = 3


# Sonnet con 16000 tokens sin streaming puede tardar varios minutos: el límite global (300 s) lo cortaría.
@shared_task(
    bind=True,
    name="apps.consultas.tasks.procesar_consulta",
    soft_time_limit=900,
    time_limit=960,
    max_retries=REINTENTOS_MAX,
)
def procesar_consulta(self, consulta_id: int, regenerar: bool = False, publicar_guardado: bool = False) -> None:
    """Avisa la consulta y genera el plan. Idempotente: una consulta `nueva` se toma con un update
    atómico a `procesando` (dos entregas de la misma tarea no avisan ni pagan dos veces);
    `regenerar=True` rehace el plan sin volver a avisar la consulta y `publicar_guardado=True`
    publica el plan ya pagado (`plan_markdown`) sin llamar a Sonnet."""
    if not regenerar:
        tomada = Consulta.objects.filter(pk=consulta_id, estado=Estado.NUEVA).update(
            estado=Estado.PROCESANDO, procesando_desde=timezone.now()
        )
        if not tomada:
            if not Consulta.objects.filter(pk=consulta_id).exists():
                log.warning("procesar_consulta: la consulta %s no existe", consulta_id)
            return
    try:
        c = Consulta.objects.get(pk=consulta_id)
    except Consulta.DoesNotExist:
        log.warning("procesar_consulta: la consulta %s no existe", consulta_id)
        return
    if not regenerar:
        _enviar(resumen_nueva(c))

    ref = f"{esc(c.nombre)}" + (f" ({esc(c.negocio)})" if c.negocio else "")
    reusar = publicar_guardado and bool(c.plan_markdown)
    if not reusar:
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
        if reusar:
            plan = _plan_guardado(c)
        else:
            plan = registry.get_llm_client().generate_work_plan(consulta)
            # Lo pagado se guarda antes de publicar: si Notion falla, se publica después sin pagar de nuevo.
            c.plan_titulo, c.plan_markdown = plan.titulo[:300], plan.markdown
            c.plan_usd = Decimal(str(plan.usd or 0))
            c.save(update_fields=["plan_titulo", "plan_markdown", "plan_usd"])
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
    except LLMUnavailable as exc:
        # Pasajero (red, sobrecarga): se reintenta en 5 min, sin repetir el aviso ni el reclamo.
        # Cada intento vuelve a reservar un lugar del tope diario (por las dudas de que se haya cobrado).
        if not self.request.called_directly and self.request.retries < self.max_retries:
            log.warning("procesar_consulta: %s; reintento en %s s", exc, REINTENTO_S)
            Consulta.objects.filter(pk=c.pk).update(procesando_desde=timezone.now())
            raise self.retry(
                exc=exc,
                countdown=REINTENTO_S,
                args=[consulta_id],
                kwargs={"regenerar": True, "publicar_guardado": publicar_guardado},
            )
        log.exception("procesar_consulta: falló el plan de la consulta %s", c.pk)
        _fallar(
            c,
            f"{type(exc).__name__}: {exc}",
            f"⚠️ No pude generar el plan de {ref}: Anthropic no responde (lo intenté {self.request.retries + 1} veces).",
            regenerar=regenerar,
        )
        return
    except Exception as exc:
        log.exception("procesar_consulta: falló el plan de la consulta %s", c.pk)
        guardado = ' (quedó guardado: "Publicar el plan guardado" en el admin)' if c.plan_markdown else ""
        _fallar(
            c,
            f"{type(exc).__name__}: {exc}",
            f"⚠️ No pude generar el plan de {ref}: {esc(type(exc).__name__)}.{guardado}",
            regenerar=regenerar,
        )
        return

    c.plan_url = url
    c.plan_usd = Decimal(str(plan.usd or 0))
    c.plan_generado = timezone.now()
    c.plan_error = ""
    c.procesando_desde = None
    if c.estado in _ESTADOS_DEL_PLAN:
        c.estado = Estado.PLAN_LISTO
    c.save(update_fields=["plan_url", "plan_usd", "plan_generado", "plan_error", "estado", "procesando_desde"])
    cabecera = "⚠️ plan incompleto (se cortó por largo; regeneralo desde el admin)" if plan.truncado else "✅ Plan listo"
    lineas = [f"{cabecera}: {esc(plan.titulo)}", url, f"💵 US$ {c.plan_usd}"]
    try:
        from apps.estudio import negocio

        presupuesto = negocio.presupuesto_auto(c)
    except Exception:  # el plan ya está: un presupuesto fallido no lo tumba
        log.exception("procesar_consulta: no se pudo armar el presupuesto de la consulta %s", c.pk)
        presupuesto = None
    if presupuesto is not None:
        total = f"{presupuesto.total:,.0f}".replace(",", ".")
        detalle = f"{total} {presupuesto.moneda}" if presupuesto.total else "precios en 0 para completar"
        lineas.append(f"🧾 Presupuesto borrador armado: {detalle} (está en Presupuestos del panel)")
    if plan.revisar:
        lineas.append("⚠️ Revisá los prompts antes de copiarlos: traen comandos, instalaciones o links.")
    _enviar("\n".join(lineas))


TRABADA_MIN = 30  # `procesando` hace más que esto: el worker murió o se reinició en el medio
TRABADA_MAX_INTENTOS = 2


@shared_task(name="apps.consultas.tasks.reencolar_consultas_trabadas")
def reencolar_consultas_trabadas() -> int:
    """Beat cada 10 min: las consultas `procesando` hace más de `TRABADA_MIN` minutos se vuelven
    a encolar con `regenerar=True` (sin repetir el aviso de consulta nueva) y `publicar_guardado`
    (si el plan ya estaba pagado, no se vuelve a llamar a Sonnet). Después de
    `TRABADA_MAX_INTENTOS` quedan fallidas con aviso. Devuelve cuántas reencoló."""
    limite = timezone.now() - timedelta(minutes=TRABADA_MIN)
    reencoladas = 0
    for c in Consulta.objects.filter(estado=Estado.PROCESANDO, procesando_desde__lt=limite):
        if c.intentos >= TRABADA_MAX_INTENTOS:
            ref = f"{esc(c.nombre)}" + (f" ({esc(c.negocio)})" if c.negocio else "")
            _fallar(
                c,
                f"El plan se trabó {c.intentos} veces (el worker se cortó)",
                f"⚠️ El plan de {ref} se trabó {c.intentos} veces: regeneralo desde el admin.",
                regenerar=True,
            )
            continue
        # Reclamo atómico: un beat lento o dos beats no la encolan dos veces.
        tomada = Consulta.objects.filter(
            pk=c.pk, estado=Estado.PROCESANDO, procesando_desde=c.procesando_desde
        ).update(procesando_desde=timezone.now(), intentos=c.intentos + 1)
        if tomada:
            log.warning("consultas: la consulta %s estaba trabada; se reencola", c.pk)
            procesar_consulta.delay(c.pk, regenerar=True, publicar_guardado=True)
            reencoladas += 1
    return reencoladas
