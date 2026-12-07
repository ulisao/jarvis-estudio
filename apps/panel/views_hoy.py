"""Vista Hoy y embudo comercial (S4). La lógica vive en `apps.estudio.hoy` / `apps.estudio.embudo`."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect

from apps.estudio import embudo as embudo_srv
from apps.estudio import negocio

from .views import render_panel


@staff_member_required
def hoy(request):
    """"Hoy" se fusionó con el inicio (2026-12): la bandeja ya trae lo del día. Links viejos van al inicio."""
    return redirect("panel:inicio")


@staff_member_required
def embudo(request):
    try:
        dias = int(request.GET.get("dias", ""))
    except ValueError:
        dias = 30
    res = embudo_srv.embudo(dias)
    tope = max((e["total"] for e in res["etapas"]), default=0) or 1
    for e in res["etapas"]:
        e["ancho"] = max(round(e["total"] * 100 / tope), 2) if e["total"] else 0
    return render_panel(request, "panel/embudo.html", "embudo", embudo=res, periodos=embudo_srv.PERIODOS,
                        ranking=negocio.ranking_rendimiento("ARS")[:10])
