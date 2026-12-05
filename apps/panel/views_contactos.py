"""Contactos: lista con búsqueda y ficha ligada a lead / consulta (11.P3)."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from django.db.models import Sum

from apps.estudio.models import Contacto, Movimiento, Proyecto

from . import crud
from .forms import ContactoForm, ContactoRapidoForm
from .views import render_panel


def contactos_ctx(q: str = "", **extra) -> dict:
    qs = Contacto.objects.select_related("lead", "consulta")
    if q:
        qs = qs.filter(Q(nombre__icontains=q) | Q(relacion__icontains=q) | Q(telefono__icontains=q)
                       | Q(email__icontains=q) | Q(instagram__icontains=q))
    return {"contactos": list(qs[:300]), "q": q, "form": ContactoRapidoForm(), **extra}


@staff_member_required
def contactos(request):
    return render_panel(request, "panel/contactos.html", "contactos", **contactos_ctx((request.GET.get("q") or "").strip()))


@staff_member_required
@require_POST
def contacto_crear(request):
    form = ContactoRapidoForm(request.POST)
    if form.is_valid():
        form.save()
        return crud.responder_lista(request, "panel/partials/contactos_lista.html", contactos_ctx(),
                                    reverse("panel:contactos"))
    ctx = contactos_ctx(error=form.resumen_errores())
    if crud.es_htmx(request):
        return render(request, "panel/partials/contactos_lista.html", ctx)
    return render_panel(request, "panel/contactos.html", "contactos", **ctx)


@staff_member_required
def contacto_detalle(request, pk: int):
    contacto = get_object_or_404(Contacto.objects.select_related("lead", "consulta"), pk=pk)
    form = ContactoForm(request.POST, instance=contacto) if request.method == "POST" else ContactoForm(instance=contacto)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("panel:contacto_detalle", pk=pk)
    cobrado = (Movimiento.objects.filter(tipo="ingreso").filter(Q(cliente=contacto) | Q(proyecto__cliente=contacto))
               .values("moneda").annotate(t=Sum("monto")).order_by("moneda"))
    return render_panel(request, "panel/contacto_detalle.html", "contactos", contacto=contacto, form=form,
                        proyectos=list(Proyecto.objects.filter(cliente=contacto)),
                        cobrado=[{"moneda": r["moneda"], "total": r["t"]} for r in cobrado])


@staff_member_required
@require_POST
def contacto_borrar(request, pk: int):
    return crud.borrar_objeto(request, Contacto, pk, reverse("panel:contactos"))
