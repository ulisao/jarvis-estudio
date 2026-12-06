"""Lado negocio (S5): presupuestos desde el plan, aceptación, cobros, horas y rendimiento.

Servicio puro: lo usan el panel, el bot y Hoy. Ninguna función manda nada afuera.

Decisiones:

* **Plan → ítems**: el plan de Sonnet (`apps/llm/prompts/work_plan.md`) no trae precios; trae una
  sección `## Etapas` con `### Etapa N — nombre` y `- **Estimación:** 6–10 h`. Cada etapa es un ítem
  `Etapa N — nombre (6–10 h)`, cantidad 1. Precio (2026-12): punto medio de las horas × precio por
  hora (`PRESUPUESTO_PRECIO_HORA_ARS`, o el que pongas en la ficha con "Recalcular"), redondeado a
  `REDONDEO_ARS`. Con precio por hora 0 queda en 0 para completar a mano. Sin etapas, un ítem con la
  necesidad de la consulta.
* **Automático**: cuando el plan de una consulta queda listo, `presupuesto_auto()` arma el borrador
  (si la consulta no tiene ninguno). Nunca se manda: Ulises lo revisa y lo pasa a "enviado".
* **Aceptar**: crea el proyecto (activo, con cliente; si hay consulta y no hay `Contacto`, lo crea) y el
  plan de cobros: anticipo `anticipo_pct`% hoy y saldo a `SALDO_DIAS` días. Es idempotente.
* **Rendimiento**: `$/hora` = cobrado (ingresos de cobros marcados cobrados) por moneda / horas totales
  del proyecto; con 0 horas es `None` (nunca divide por cero).
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import Cobro, Contacto, Movimiento, Presupuesto, PresupuestoItem, Proyecto, RegistroHoras

SALDO_DIAS = 30
ANTICIPO_PCT = 50
MONEDAS = tuple(Movimiento.Moneda.values)

_SECCION_ETAPAS = re.compile(r"^##\s+Etapas\s*$(?P<cuerpo>.*?)(?=^##\s|\Z)", re.M | re.S)
_ETAPA = re.compile(r"^###\s+(?P<titulo>Etapa\s+\d+.*?)\s*$(?P<cuerpo>.*?)(?=^###\s|\Z)", re.M | re.S)
_ESTIMACION = re.compile(r"\*\*Estimaci[oó]n:\*\*\s*(?P<h>.+)")
_HORAS_RANGO = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:[–—-]|a)\s*(\d+(?:[.,]\d+)?)\s*(?:h\b|hs\b|horas)", re.I)
_HORAS_UNA = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:h\b|hs\b|horas)", re.I)
REDONDEO_ARS = Decimal(1000)


def horas_de(texto: str) -> Decimal | None:
    """Horas estimadas de un texto: punto medio de "6–10 h" o el número de "8 h". None si no hay."""
    texto = texto or ""
    m = _HORAS_RANGO.search(texto)
    if m:
        a, b = (Decimal(x.replace(",", ".")) for x in m.groups())
        return (a + b) / 2
    m = _HORAS_UNA.search(texto)
    return Decimal(m.group(1).replace(",", ".")) if m else None


def precio_hora_default() -> Decimal:
    from django.conf import settings

    try:
        return Decimal(str(getattr(settings, "PRESUPUESTO_PRECIO_HORA_ARS", 0) or 0))
    except Exception:
        return Decimal(0)


def precio_por_horas(horas: Decimal | None, precio_hora: Decimal) -> Decimal:
    if not horas or precio_hora <= 0:
        return Decimal(0)
    monto = horas * precio_hora
    return (monto / REDONDEO_ARS).quantize(Decimal(1), rounding=ROUND_HALF_UP) * REDONDEO_ARS


def items_desde_plan(markdown: str, precio_hora: Decimal = Decimal(0)) -> list[dict]:
    """Un ítem por etapa de la sección `## Etapas` del plan, con precio por horas (0 si no hay precio
    por hora o estimación). Vacío si no hay etapas."""
    seccion = _SECCION_ETAPAS.search(markdown or "")
    if not seccion:
        return []
    items = []
    for m in _ETAPA.finditer(seccion.group("cuerpo")):
        est = _ESTIMACION.search(m.group("cuerpo"))
        descripcion = m.group("titulo") + (f" ({est.group('h').strip()})" if est else "")
        precio = precio_por_horas(horas_de(est.group("h")) if est else None, precio_hora)
        items.append({"descripcion": descripcion[:300], "cantidad": Decimal(1), "precio_unitario": precio})
    return items


def _plan_markdown(consulta) -> str:
    plan = consulta.planes.first()
    return (plan.markdown if plan and plan.markdown else consulta.plan_markdown) or ""


def crear_presupuesto_desde_consulta(consulta, precio_hora: Decimal | None = None) -> Presupuesto:
    from apps.consultas.models import Necesidad

    items = items_desde_plan(_plan_markdown(consulta), precio_hora_default() if precio_hora is None else precio_hora)
    if not items:
        etiqueta = Necesidad(consulta.necesidad).label if consulta.necesidad in Necesidad.values else "Servicio"
        items = [{"descripcion": f"{etiqueta} — {consulta.negocio or consulta.nombre}"[:300],
                  "cantidad": Decimal(1), "precio_unitario": Decimal(0)}]
    with transaction.atomic():
        p = Presupuesto.objects.create(consulta=consulta, cliente=Contacto.objects.filter(consulta=consulta).first())
        PresupuestoItem.objects.bulk_create([PresupuestoItem(presupuesto=p, **i) for i in items])
    return p


def presupuesto_auto(consulta) -> Presupuesto | None:
    """Plan listo → presupuesto borrador con precios. Solo si la consulta todavía no tiene uno."""
    if consulta.presupuestos.exists() or not _plan_markdown(consulta):
        return None
    p = crear_presupuesto_desde_consulta(consulta)
    p.notas = p.notas or (
        f"Precios calculados con {precio_hora_default():,.0f} ARS la hora sobre la estimación del plan. "
        "Revisalos antes de enviar."
    ).replace(",", ".")
    p.save(update_fields=["notas"])
    return p


def recalcular(p: Presupuesto, precio_hora: Decimal) -> int:
    """Reprecia los ítems que traen horas en la descripción ("(6–10 h)"). Devuelve cuántos cambió."""
    cambiados = 0
    for item in p.items.all():
        horas = horas_de(item.descripcion)
        if horas is None:
            continue
        item.cantidad = Decimal(1)
        item.precio_unitario = precio_por_horas(horas, precio_hora)
        item.save(update_fields=["cantidad", "precio_unitario"])
        cambiados += 1
    return cambiados


def _contacto_de_consulta(consulta) -> Contacto:
    dato = consulta.contacto.strip()
    return Contacto.objects.create(
        nombre=consulta.nombre, relacion=consulta.negocio, consulta=consulta, instagram=consulta.instagram,
        email=dato if "@" in dato else "", telefono="" if "@" in dato else dato,
    )


def _centavos(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def aceptar_presupuesto(p: Presupuesto, crear_proyecto: bool = True, anticipo_pct: int = ANTICIPO_PCT,
                        hoy: date | None = None) -> Proyecto | None:
    """Marca aceptado y, si se pide, crea el proyecto y sus cobros (anticipo + saldo). Idempotente."""
    hoy = hoy or timezone.localdate()
    with transaction.atomic():
        p = Presupuesto.objects.select_for_update().get(pk=p.pk)
        p.estado = Presupuesto.Estado.ACEPTADO
        if crear_proyecto and p.proyecto_id is None:
            if p.cliente_id is None and p.consulta_id:
                p.cliente = Contacto.objects.filter(consulta=p.consulta).first() or _contacto_de_consulta(p.consulta)
            nombre = (p.consulta.negocio if p.consulta_id and p.consulta.negocio else "") or (
                p.cliente.nombre if p.cliente_id else f"Presupuesto {p.numero}")
            p.proyecto = Proyecto.objects.create(
                nombre=nombre[:200], estado=Proyecto.Estado.ACTIVO, cliente=p.cliente,
                proximo_paso="Cobrar el anticipo y arrancar",
            )
            total = p.total
            if total > 0:
                anticipo = _centavos(total * anticipo_pct / 100)
                cobros = [("Anticipo %d%%" % anticipo_pct, anticipo, hoy)]
                if total - anticipo > 0:
                    cobros.append(("Saldo", total - anticipo, hoy + timedelta(days=SALDO_DIAS)))
                for desc, monto, venc in cobros:
                    Cobro.objects.create(proyecto=p.proyecto, presupuesto=p, descripcion=desc, monto=monto,
                                         moneda=p.moneda, vencimiento=venc)
        p.save()
    return p.proyecto


def guardar_pdf_adjunto(p: Presupuesto, destino):
    """Adjunta el PDF del presupuesto a `destino` (consulta o proyecto) vía `archivos.servicios`."""
    from apps.archivos import servicios

    from .pdf import generar_pdf

    contenido = ContentFile(generar_pdf(p))
    return servicios.crear_adjunto(destino, contenido, nombre=f"presupuesto-{p.numero}.pdf")


def resumen_proyecto(proyecto: Proyecto) -> dict:
    """Horas totales, cobrado por moneda y $/hora por moneda (None si no hay horas)."""
    horas = RegistroHoras.objects.filter(proyecto=proyecto).aggregate(t=Sum("horas"))["t"] or Decimal(0)
    cobrado = {m: Decimal(0) for m in MONEDAS}
    for r in Cobro.objects.filter(proyecto=proyecto, estado=Cobro.Estado.COBRADO).values("moneda").annotate(t=Sum("monto")):
        cobrado[r["moneda"]] = r["t"]
    por_hora = {m: (_centavos(cobrado[m] / horas) if horas else None) for m in MONEDAS}
    return {"horas": horas, "cobrado": cobrado, "por_hora": por_hora}


def ranking_rendimiento(moneda: str = "ARS") -> list[dict]:
    """Proyectos con horas, de más a menos $/hora en `moneda`."""
    filas = []
    for p in Proyecto.objects.filter(registros_horas__isnull=False).distinct():
        r = resumen_proyecto(p)
        if r["por_hora"].get(moneda) is not None:
            filas.append({"proyecto": p, "horas": r["horas"], "cobrado": r["cobrado"][moneda],
                          "por_hora": r["por_hora"][moneda]})
    return sorted(filas, key=lambda f: (-f["por_hora"], f["proyecto"].pk))


def registrar_horas(proyecto: Proyecto, horas: Decimal, nota: str = "", fecha: date | None = None) -> RegistroHoras:
    """Único punto de alta de horas (panel y bot): 0 < horas <= 24."""
    if not (Decimal(0) < horas <= 24):
        raise ValueError("Las horas deben ser mayores que 0 y hasta 24.")
    return RegistroHoras.objects.create(proyecto=proyecto, horas=horas, nota=nota[:300],
                                        fecha=fecha or timezone.localdate())
