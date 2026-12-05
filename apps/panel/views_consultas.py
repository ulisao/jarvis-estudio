"""Consultas y planes de trabajo en el panel (11.P2)."""

from __future__ import annotations

import re

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from apps.consultas.models import Consulta, Estado
from apps.estudio.models import PlanTrabajo

from .markdown import render as render_markdown
from .views_archivos import contexto_archivos
from .views import render_panel

_PLAN_URL = re.compile(r"/panel/consultas/planes/(\d+)/?$")


def plan_de(consulta: Consulta) -> PlanTrabajo | None:
    """Plan ligado por FK; si no, el que apunta `plan_url` (URL del panel)."""
    plan = consulta.planes.first()
    if plan or not consulta.plan_url:
        return plan
    m = _PLAN_URL.search(consulta.plan_url)
    return PlanTrabajo.objects.filter(pk=int(m.group(1))).first() if m else None


def _plan_ctx(plan: PlanTrabajo | None, **extra) -> dict:
    instagram = plan.consulta.instagram if plan and plan.consulta_id else ""
    return {
        "plan": plan,
        "plan_html": render_markdown(plan.markdown, instagram=instagram) if plan else "",
        "estados_plan": PlanTrabajo.Estado.choices,
        **extra,
    }


@staff_member_required
def consultas(request):
    estado = (request.GET.get("estado") or "").strip()
    qs = Consulta.objects.all()
    if estado in Estado.values:
        qs = qs.filter(estado=estado)
    else:
        estado = ""
    return render_panel(request, "panel/consultas.html", "consultas",
                        consultas=list(qs[:200]), estado=estado, estados=Estado.choices)


@staff_member_required
def consulta_detalle(request, pk: int):
    consulta = get_object_or_404(Consulta, pk=pk)
    plan = plan_de(consulta)
    return render_panel(request, "panel/consulta_detalle.html", "consultas",
                        consulta=consulta, estados=Estado.choices, **contexto_archivos(consulta), **_plan_ctx(plan))


@staff_member_required
@require_POST
def consulta_estado(request, pk: int):
    consulta = get_object_or_404(Consulta, pk=pk)
    nuevo = request.POST.get("estado", "")
    if nuevo not in Estado.values:
        return HttpResponseBadRequest("Estado inválido")
    consulta.estado = nuevo
    consulta.save(update_fields=["estado"])
    return render(request, "panel/partials/consulta_estado.html",
                  {"consulta": consulta, "estados": Estado.choices})


@staff_member_required
def plan_detalle(request, pk: int):
    plan = get_object_or_404(PlanTrabajo, pk=pk)
    return render_panel(request, "panel/plan_detalle.html", "consultas", **_plan_ctx(plan))


@staff_member_required
@require_POST
def plan_editar(request, pk: int):
    plan = get_object_or_404(PlanTrabajo, pk=pk)
    estado = request.POST.get("estado", plan.estado)
    if estado not in PlanTrabajo.Estado.values:
        return HttpResponseBadRequest("Estado inválido")
    plan.markdown = request.POST.get("markdown", plan.markdown)
    plan.estado = estado
    plan.save(update_fields=["markdown", "estado", "actualizado"])
    if request.headers.get("HX-Request"):
        return render(request, "panel/partials/plan.html", _plan_ctx(plan, guardado=True))
    return render_panel(request, "panel/plan_detalle.html", "consultas", **_plan_ctx(plan, guardado=True))
