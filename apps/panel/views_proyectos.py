"""Proyectos: tablero por estado y ficha con próximo paso y movimientos (11.P3)."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.estudio.models import Movimiento, Proyecto

from . import crud
from .forms import ProyectoForm, ProyectoRapidoForm
from .views_archivos import contexto_archivos
from .views_negocio import contexto_negocio
from .views import render_panel

POR_COLUMNA = 40


def tablero_ctx(**extra) -> dict:
    columnas = []
    for valor, etiqueta in Proyecto.Estado.choices:
        qs = Proyecto.objects.filter(estado=valor)
        columnas.append({"estado": valor, "label": etiqueta, "total": qs.count(), "proyectos": list(qs[:POR_COLUMNA])})
    return {"columnas": columnas, "estados": Proyecto.Estado.choices, "form": ProyectoRapidoForm(), **extra}


@staff_member_required
def proyectos(request):
    return render_panel(request, "panel/proyectos.html", "proyectos", **tablero_ctx())


@staff_member_required
@require_POST
def proyecto_crear(request):
    form = ProyectoRapidoForm(request.POST)
    if form.is_valid():
        form.save()
        return crud.responder_lista(request, "panel/partials/proyectos_tablero.html", tablero_ctx(),
                                    reverse("panel:proyectos"))
    ctx = tablero_ctx(error=form.resumen_errores())
    if crud.es_htmx(request):
        return render(request, "panel/partials/proyectos_tablero.html", ctx)
    return render_panel(request, "panel/proyectos.html", "proyectos", **ctx)


@staff_member_required
@require_POST
def proyecto_estado(request, pk: int):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    nuevo = request.POST.get("estado", "")
    if nuevo not in Proyecto.Estado.values:
        return HttpResponseBadRequest("Estado inválido")
    proyecto.estado = nuevo
    proyecto.save(update_fields=["estado", "actualizado"])
    return crud.responder_lista(request, "panel/partials/proyectos_tablero.html", tablero_ctx(),
                                reverse("panel:proyectos"))


@staff_member_required
def proyecto_detalle(request, pk: int):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    form = ProyectoForm(request.POST, instance=proyecto) if request.method == "POST" else ProyectoForm(instance=proyecto)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("panel:proyecto_detalle", pk=pk)
    return render_panel(request, "panel/proyecto_detalle.html", "proyectos", proyecto=proyecto, form=form, **contexto_archivos(proyecto), **contexto_negocio(proyecto),
                        movimientos=list(Movimiento.objects.filter(proyecto=proyecto)[:100]))


@staff_member_required
@require_POST
def proyecto_borrar(request, pk: int):
    return crud.borrar_objeto(request, Proyecto, pk, reverse("panel:proyectos"))
