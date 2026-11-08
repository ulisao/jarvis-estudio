"""Vista "Hoy" (S4): qué publicar, a quién responder, qué cobrar y qué hacer. Servicio puro.

Lo usan el panel (`/panel/hoy/` y el inicio), el comando `/hoy` del bot y el brief diario:
la lógica vive acá y los demás solo la formatean.

    res = resumen_hoy(ahora)   # ahora: datetime aware (default: now); "hoy" es el día en Córdoba

Cada ítem trae `url` (ruta del panel, sin dominio; el bot le antepone `PANEL_BASE_URL`).

Decisiones (leídas de las máquinas de estado reales):

* **Publicar**: `PiezaContenido` en `programado` con `fecha` = hoy (Córdoba), ordenadas por hora
  (sin hora cuenta `PUBLICACION_HORA_DEFAULT`). `tiene_archivos` = tiene `Adjunto`s;
  `enviada` = ya se mandó a Telegram (`enviada_telegram`).
* **Responder**, lo que espera una acción de Ulises (no de un tercero):
  - Lead en `contactar` (decidió contactarlo y todavía no lo hizo) o en `mas_tarde` con
    `next_action_at` vencido (volvió al brief). `nuevo`/`sugerido` son bandeja de triage (los
    maneja el brief de leads), `contactado`/`reunion` esperan a la otra parte, `cliente` y
    `descartado` están cerrados. Edad = desde `updated_at` (cuándo entró a ese estado).
  - Consulta en `nueva`, `plan_listo` o `plan_fallido` (nadie le respondió todavía; `contactada`
    es "ya respondí", `descartada` está cerrada y `procesando` es transitorio) recibida hace más de
    `horas_responder` horas (default 2: las más frescas todavía no corren). Edad = desde `recibida`.
  Todo junto, la más vieja primero.
* **Tareas**: `Tarea` no hecha con fecha <= hoy (`vencida` si es anterior) + `Compromiso` cuyo
  inicio cae hoy en Córdoba.
* **Cobrar**: `cobros_pendientes()`: cobros pendientes vencidos, de hoy o de los próximos 7 días (T6).
* **Números**: leads y consultas desde el lunes (Córdoba), ingresos del mes por moneda.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import timezone

from .models import Compromiso, Movimiento, PiezaContenido, Tarea

HORAS_RESPONDER = 2
LEADS_ESPERAN = ("contactar",)  # + mas_tarde vencido, ver `_responder`
CONSULTAS_ESPERAN = ("nueva", "plan_listo", "plan_fallido")


def hora_default() -> time:
    from .tasks import hora_default as _hora

    return _hora()


def _tz() -> ZoneInfo:
    return ZoneInfo(settings.TIME_ZONE)


def _url(nombre: str, *args) -> str:
    return reverse(f"panel:{nombre}", args=args)


COBROS_DIAS_ADELANTE = 7


def cobros_pendientes(ahora: datetime | None = None) -> list[dict[str, Any]]:
    """Cobros pendientes vencidos, de hoy o de los próximos 7 días (T6), el más atrasado primero.
    Ítems `{"titulo", "detalle", "vencido", "url"}`."""
    from .models import Cobro

    ahora = ahora or timezone.now()
    hoy = ahora.astimezone(_tz()).date()
    qs = Cobro.objects.filter(
        estado=Cobro.Estado.PENDIENTE, vencimiento__lte=hoy + timedelta(days=COBROS_DIAS_ADELANTE)
    ).select_related("proyecto")
    return [
        {
            "titulo": f"{c.descripcion} — {c.proyecto.nombre}",
            "detalle": f"{c.monto:,.0f} {c.moneda} · vence {c.vencimiento:%d/%m}".replace(",", "."),
            "vencido": c.vencimiento < hoy, "url": _url("proyecto_detalle", c.proyecto_id),
        }
        for c in qs
    ]


def _publicar(hoy: date) -> list[dict[str, Any]]:
    from apps.archivos import servicios

    default = hora_default()
    piezas = PiezaContenido.objects.filter(estado=PiezaContenido.Estado.PROGRAMADO, fecha=hoy)
    items = [
        {
            "id": p.pk, "titulo": p.idea, "hora": p.hora or default, "tiene_caption": bool(p.caption.strip()),
            "tiene_archivos": servicios.adjuntos_de(p).exists(), "enviada": p.enviada_telegram is not None,
            "url": _url("pieza_detalle", p.pk),
        }
        for p in piezas
    ]
    return sorted(items, key=lambda x: (x["hora"], x["id"]))


def _horas(desde: datetime, ahora: datetime) -> int:
    return max(0, int((ahora - desde).total_seconds() // 3600))


def _responder(ahora: datetime, horas_responder: int) -> list[dict[str, Any]]:
    from apps.consultas.models import Consulta
    from apps.leads.models import Lead

    items: list[tuple[datetime, dict[str, Any]]] = []
    leads = Lead.objects.filter(
        Q(status__in=LEADS_ESPERAN) | Q(status="mas_tarde", next_action_at__lte=ahora)
    )
    for lead in leads:
        items.append((lead.updated_at, {
            "tipo": "lead", "id": lead.pk, "titulo": lead.nombre,
            "detalle": " · ".join(x for x in (lead.rubro, lead.localidad) if x),
            "edad_horas": _horas(lead.updated_at, ahora), "url": _url("lead_detalle", lead.pk),
        }))
    corte = ahora - timedelta(hours=horas_responder)
    for c in Consulta.objects.filter(estado__in=CONSULTAS_ESPERAN, recibida__lte=corte):
        items.append((c.recibida, {
            "tipo": "consulta", "id": c.pk, "titulo": c.nombre, "detalle": c.negocio,
            "edad_horas": _horas(c.recibida, ahora), "url": _url("consulta_detalle", c.pk),
        }))
    return [item for _, item in sorted(items, key=lambda x: x[0])]


def _tareas(hoy: date, tz: ZoneInfo) -> list[dict[str, Any]]:
    items = [
        {"tipo": "tarea", "id": t.pk, "titulo": t.titulo, "fecha": t.fecha, "hora": t.hora, "vencida": t.fecha < hoy,
         "url": _url("agenda")}
        for t in Tarea.objects.filter(fecha__lte=hoy).exclude(estado=Tarea.Estado.HECHA).order_by("fecha", "hora", "id")
    ]
    inicio = datetime.combine(hoy, time.min, tzinfo=tz)
    for c in Compromiso.objects.filter(inicio__gte=inicio, inicio__lt=inicio + timedelta(days=1)):
        items.append({"tipo": "compromiso", "id": c.pk, "titulo": c.titulo, "fecha": hoy, "vencida": False,
                      "hora": None if c.todo_el_dia else c.inicio.astimezone(tz).time(), "url": _url("agenda")})
    return items


def _numeros(hoy: date, tz: ZoneInfo) -> dict[str, Any]:
    from apps.consultas.models import Consulta
    from apps.leads.models import Lead

    lunes = datetime.combine(hoy - timedelta(days=hoy.weekday()), time.min, tzinfo=tz)
    ingresos = {
        r["moneda"]: r["t"]
        for r in Movimiento.objects.filter(tipo="ingreso", fecha__year=hoy.year, fecha__month=hoy.month)
        .values("moneda").annotate(t=Sum("monto"))
    }
    return {
        "leads_semana": Lead.objects.filter(created_at__gte=lunes).count(),
        "consultas_semana": Consulta.objects.filter(recibida__gte=lunes).count(),
        "ingresos_mes": {m: ingresos.get(m, Decimal(0)) for m in Movimiento.Moneda.values},
    }


def resumen_hoy(ahora: datetime | None = None, horas_responder: int = HORAS_RESPONDER) -> dict[str, Any]:
    ahora = ahora or timezone.now()
    tz = _tz()
    hoy = ahora.astimezone(tz).date()
    return {
        "fecha": hoy,
        "publicar": _publicar(hoy),
        "responder": _responder(ahora, horas_responder),
        "tareas": _tareas(hoy, tz),
        "cobrar": cobros_pendientes(ahora),
        "numeros": _numeros(hoy, tz),
    }
