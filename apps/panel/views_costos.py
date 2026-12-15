"""Costos de API del mes contra los límites de `core.costs` (11.P4). Solo lectura."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required

from core import costs
from core.costs.models import ApiCost

from . import charts
from .views import render_panel

NOMBRES = {"anthropic": "Anthropic", "google_places": "Google Places", "vapi": "Vapi (histórico)", "apify": "Apify", "elevenlabs": "ElevenLabs (voz de reels)"}


def _por_area() -> list[dict]:
    """Topes propios de cada equipo dentro del presupuesto general (lo que cada uno puede gastar)."""
    from apps.leads import demos

    from .views_marketing import gasto_del_mes

    mk = gasto_del_mes()
    filas = [
        {"area": "Ventas", "nombre": "Dossiers de leads", "gasto": demos.gastado_mes(), "limite": demos.tope_mes()},
        {"area": "Marketing", "nombre": "Guiones, piezas y brief", "gasto": mk["guiones"], "limite": mk["tope"]},
    ]
    for f in filas:
        f["pct"] = charts.percent(f["gasto"], f["limite"])
    return filas


@staff_member_required
def costos(request):
    por_proveedor = costs.month_by_provider()
    filas = []
    for proveedor in costs.BASE_PROVIDERS:
        gasto = por_proveedor[proveedor]
        if proveedor == "vapi" and not gasto:  # la voz se eliminó el 2026-11-08: solo si quedó gasto
            continue
        limite = costs.provider_cap(proveedor) or costs.limit_for(proveedor)
        filas.append({"proveedor": proveedor, "nombre": NOMBRES[proveedor], "gasto": gasto, "limite": limite,
                      "pct": charts.percent(gasto, limite)})
    total, tope = costs.month_total_general(), costs.limit_for("anthropic:haiku")
    areas = _por_area()
    inicio, fin = costs.month_bounds()
    return render_panel(
        request, "panel/costos.html", "costos",
        filas=filas, areas=areas, total=total, tope=tope, pct=charts.percent(total, tope),
        freno=costs.limit_for("anthropic:sonnet"),
        movimientos=list(ApiCost.objects.filter(fecha__gte=inicio, fecha__lt=fin).order_by("-fecha", "-id")[:25]),
    )
