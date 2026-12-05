"""Embudo comercial (S4): leads → consultas → (presupuestos, T6) → proyectos → cobrado.

    embudo(dias, ahora) -> {"dias", "etapas": [{clave, label, total, conversion, mayor_caida}], "mayor_caida"}

Cómo se conectan las etapas (con las FKs reales):

* **Leads**: `Lead.created_at` dentro del período.
* **Consultas**: `Consulta.recibida` dentro del período. Leads y consultas son dos orígenes de
  entrada distintos (la web no pasa por un lead), así que el % entre ambos es una razón aproximada,
  no una cohorte estricta.
* **Proyectos**: `Proyecto` con `cliente` (un `Contacto`). Cuenta en el período según el origen
  del cliente: `Contacto.consulta.recibida`, si no `Contacto.lead.created_at`, y si el contacto
  no viene de ninguno, `Proyecto.actualizado`. Un proyecto sin cliente no entra al embudo.
* **Cobrado**: de esos proyectos, los que tienen al menos un `Movimiento` de tipo ingreso.

`conversion` = % de la etapa sobre la anterior (None si la anterior es 0 o es la primera). La
`mayor_caida` es la etapa con menor conversión **menor a 100%** (None si no hay ninguna).

**Presupuestos** (T6): `Presupuesto.creado` dentro del período. Al aceptar uno se crea el
`Proyecto` con su cliente, que es lo que cuenta la etapa siguiente.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

from django.utils import timezone

from .models import Proyecto

PERIODOS = (30, 90, 365)
Contador = Callable[[datetime, datetime], int]


def _leads(desde: datetime, hasta: datetime) -> int:
    from apps.leads.models import Lead

    return Lead.objects.filter(created_at__gte=desde, created_at__lte=hasta).count()


def _consultas(desde: datetime, hasta: datetime) -> int:
    from apps.consultas.models import Consulta

    return Consulta.objects.filter(recibida__gte=desde, recibida__lte=hasta).count()


def _presupuestos(desde: datetime, hasta: datetime) -> int:
    from .models import Presupuesto

    return Presupuesto.objects.filter(creado__gte=desde, creado__lte=hasta).count()


def _proyectos_del_periodo(desde: datetime, hasta: datetime) -> list[Proyecto]:
    proyectos = Proyecto.objects.filter(cliente__isnull=False).select_related("cliente__consulta", "cliente__lead")
    out = []
    for p in proyectos:
        c = p.cliente
        origen = (c.consulta.recibida if c.consulta else None) or (c.lead.created_at if c.lead else None) or p.actualizado
        if desde <= origen <= hasta:
            out.append(p)
    return out


def _proyectos(desde: datetime, hasta: datetime) -> int:
    return len(_proyectos_del_periodo(desde, hasta))


def _cobrado(desde: datetime, hasta: datetime) -> int:
    from .models import Movimiento

    ids = [p.pk for p in _proyectos_del_periodo(desde, hasta)]
    return Movimiento.objects.filter(proyecto_id__in=ids, tipo="ingreso").values("proyecto_id").distinct().count()


# Una entrada por etapa, en orden.
ETAPAS: list[tuple[str, str, Contador]] = [
    ("leads", "Leads", _leads),
    ("consultas", "Consultas", _consultas),
    ("presupuestos", "Presupuestos", _presupuestos),
    ("proyectos", "Proyectos", _proyectos),
    ("cobrado", "Cobrado", _cobrado),
]


def embudo(dias: int = 30, ahora: datetime | None = None) -> dict:
    dias = dias if dias in PERIODOS else 30
    hasta = ahora or timezone.now()
    desde = hasta - timedelta(days=dias)
    etapas = []
    previo: int | None = None
    for clave, label, contar in ETAPAS:
        total = contar(desde, hasta)
        conversion = round(total * 100 / previo) if previo else None
        etapas.append({"clave": clave, "label": label, "total": total, "conversion": conversion, "mayor_caida": False})
        previo = total
    caidas = [e for e in etapas if e["conversion"] is not None and e["conversion"] < 100]
    peor = min(caidas, key=lambda e: e["conversion"]) if caidas else None
    if peor:
        peor["mayor_caida"] = True
    return {"dias": dias, "etapas": etapas, "mayor_caida": peor["clave"] if peor else None}
