"""Piezas comunes del CRUD con HTMX (11.P3 / 11.P4).

Convención: crear y cambiar estado devuelven el parcial de la lista (HTMX) o redirigen (sin HTMX);
editar es una página con formulario; borrar redirige con `HX-Redirect` (o 302).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from .views import render_panel


def es_htmx(request) -> bool:
    return bool(request.headers.get("HX-Request"))


def ir_a(request, url: str):
    """Redirige; con HTMX lo hace del lado del cliente (recarga la página completa)."""
    if es_htmx(request):
        return HttpResponse(headers={"HX-Redirect": url})
    return redirect(url)


def responder_lista(request, parcial: str, ctx: dict, destino: str):
    """HTMX: el parcial de la lista. Sin HTMX: vuelve a la lista."""
    if es_htmx(request):
        return render(request, parcial, ctx)
    return redirect(destino)


def editar_simple(request, modelo, formulario, pk, *, seccion: str, titulo: str, volver: str):
    obj = get_object_or_404(modelo, pk=pk)
    form = formulario(request.POST, instance=obj) if request.method == "POST" else formulario(instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect(volver)
    return render_panel(request, "panel/editar.html", seccion, form=form, titulo=titulo, volver=volver, objeto=obj)


def borrar_objeto(request, modelo, pk, destino: str):
    get_object_or_404(modelo, pk=pk).delete()
    return ir_a(request, destino)


def parse_fecha(valor, defecto: date) -> date:
    try:
        return date.fromisoformat((valor or "").strip())
    except ValueError:
        return defecto


def parse_mes(valor, defecto: date) -> date:
    """'YYYY-MM' -> primer día de ese mes (si no se entiende, el mes de `defecto`)."""
    try:
        d = datetime.strptime((valor or "").strip(), "%Y-%m").date()
    except ValueError:
        d = defecto
    return d.replace(day=1)


def mes_str(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def mes_anterior(primero: date) -> date:
    return (primero - timedelta(days=1)).replace(day=1)


def mes_siguiente(primero: date) -> date:
    return (primero + timedelta(days=32)).replace(day=1)
