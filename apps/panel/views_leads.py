"""Leads en el panel (11.P2): tablero por estado, tabla filtrable, ficha y acciones HTMX."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from apps.leads.models import Interaction, Lead
from core.contracts import types as ct

from .views import render_panel

STATUS = [s.value for s in ct.LeadStatus]
STATUS_LABELS = {s: s.replace("_", " ").capitalize() for s in STATUS}
SERVICIOS = [(s.value, s.value.replace("_", " ").capitalize()) for s in ct.ServiceKind]
POR_COLUMNA = 30


def _int(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _filtrar(request):
    qs = Lead.objects.all()
    f = {k: (request.GET.get(k) or "").strip() for k in ("q", "rubro", "servicio", "status", "score_min", "score_max")}
    if f["q"]:
        qs = qs.filter(nombre__icontains=f["q"])
    if f["rubro"]:
        qs = qs.filter(rubro=f["rubro"])
    if f["servicio"] in dict(SERVICIOS):
        qs = qs.filter(servicio_sugerido=f["servicio"])
    if f["status"] in STATUS:
        qs = qs.filter(status=f["status"])
    if (lo := _int(f["score_min"])) is not None:
        qs = qs.filter(score__gte=lo)
    if (hi := _int(f["score_max"])) is not None:
        qs = qs.filter(score__lte=hi)
    return qs, f


@staff_member_required
def leads(request):
    vista = "tabla" if request.GET.get("vista") == "tabla" else "tablero"
    qs, filtros = _filtrar(request)
    ctx = {
        "vista": vista,
        "filtros": filtros,
        "rubros": sorted(Lead.objects.exclude(rubro="").order_by().values_list("rubro", flat=True).distinct()),
        "servicios": SERVICIOS,
        "estados": [(s, STATUS_LABELS[s]) for s in STATUS],
    }
    if vista == "tabla":
        ctx["leads"] = list(qs[:300])
    else:
        columnas = []
        for s in STATUS:
            col = qs.filter(status=s)
            columnas.append(
                {"status": s, "label": STATUS_LABELS[s], "total": col.count(), "leads": list(col[:POR_COLUMNA])}
            )
        ctx["columnas"] = columnas
    return render_panel(request, "panel/leads.html", "leads", **ctx)


def _ficha_ctx(lead: Lead) -> dict:
    return {
        "lead": lead,
        "interacciones": list(lead.interactions.order_by("-created_at", "-id")),
        "estados": [(s, STATUS_LABELS[s]) for s in STATUS],
        "estado_label": STATUS_LABELS.get(lead.status, lead.status),
        "web_check": lead.web_check or {},
    }


@staff_member_required
def lead_detalle(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    return render_panel(request, "panel/lead_detalle.html", "leads", **_ficha_ctx(lead))


def _responder_ficha(request, lead: Lead):
    """HTMX: devuelve solo el bloque de la ficha; sin HTMX, el detalle completo."""
    ctx = _ficha_ctx(lead)
    if request.headers.get("HX-Request"):
        return render(request, "panel/partials/lead_ficha.html", ctx)
    return render_panel(request, "panel/lead_detalle.html", "leads", **ctx)


def _cambiar_estado(lead: Lead, nuevo: str) -> None:
    anterior = lead.status
    if anterior == nuevo:
        return
    lead.status = nuevo
    lead.save(update_fields=["status", "updated_at"])
    Interaction.objects.create(
        lead=lead, kind=ct.InteractionKind.ESTADO.value,
        text=f"{STATUS_LABELS.get(anterior, anterior)} → {STATUS_LABELS[nuevo]}",
        extra={"origen": "panel", "de": anterior, "a": nuevo},
    )


@staff_member_required
@require_POST
def lead_estado(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    nuevo = request.POST.get("status", "")
    if nuevo not in STATUS:
        return HttpResponseBadRequest("Estado inválido")
    _cambiar_estado(lead, nuevo)
    return _responder_ficha(request, lead)


@staff_member_required
@require_POST
def lead_descartar(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    _cambiar_estado(lead, ct.LeadStatus.DESCARTADO.value)
    return _responder_ficha(request, lead)


@staff_member_required
@require_POST
def lead_nota(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    texto = (request.POST.get("texto") or "").strip()
    if not texto:
        return HttpResponse("La nota está vacía.", status=400)
    Interaction.objects.create(lead=lead, kind=ct.InteractionKind.NOTA.value, text=texto[:4000],
                               extra={"origen": "panel"})
    return _responder_ficha(request, lead)
