"""Ideas: captura rápida y lista con filtro por etiqueta (11.P3)."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.estudio.models import Idea

from . import crud
from .forms import IdeaForm, IdeaRapidaForm
from .views import render_panel


def ideas_ctx(filtro: str = "", **extra) -> dict:
    qs = Idea.objects.all()
    if filtro:
        qs = qs.filter(etiqueta=filtro)
    etiquetas = sorted(Idea.objects.exclude(etiqueta="").order_by().values_list("etiqueta", flat=True).distinct())
    return {"ideas": list(qs[:200]), "etiquetas": etiquetas, "filtro": filtro, "form": IdeaRapidaForm(), **extra}


@staff_member_required
def ideas(request):
    filtro = (request.GET.get("etiqueta") or "").strip()
    return render_panel(request, "panel/ideas.html", "ideas", **ideas_ctx(filtro))


@staff_member_required
@require_POST
def idea_crear(request):
    filtro = (request.POST.get("filtro") or "").strip()
    form = IdeaRapidaForm(request.POST)
    if form.is_valid():
        form.save()
        return crud.responder_lista(request, "panel/partials/ideas_lista.html", ideas_ctx(filtro), reverse("panel:ideas"))
    ctx = ideas_ctx(filtro, error=form.resumen_errores())
    if crud.es_htmx(request):
        return render(request, "panel/partials/ideas_lista.html", ctx)
    return render_panel(request, "panel/ideas.html", "ideas", **ctx)


@staff_member_required
def idea_editar(request, pk: int):
    return crud.editar_simple(request, Idea, IdeaForm, pk, seccion="ideas", titulo="Editar idea",
                              volver=reverse("panel:ideas"))


@staff_member_required
@require_POST
def idea_borrar(request, pk: int):
    return crud.borrar_objeto(request, Idea, pk, reverse("panel:ideas"))
