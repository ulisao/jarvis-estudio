"""Contenido de Instagram: calendario mensual, tablero, banco por pilar, ficha y estrategia (11.P4)."""

from __future__ import annotations

import calendar as pycal
import logging
from datetime import timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.estudio.models import PiezaContenido

from . import crud, views_marketing
from .forms import PiezaForm, PiezaRapidaForm, PublicadaForm
from .nav import MARKETING_TABS
from .views import render_panel

log = logging.getLogger(__name__)

VISTAS = (("calendario", "Calendario"), ("tablero", "Tablero"), ("banco", "Banco de ideas"))
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
DIAS_CORTOS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")


def tablero_ctx() -> dict:
    columnas = []
    for valor, etiqueta in PiezaContenido.Estado.choices:
        piezas = list(PiezaContenido.objects.filter(estado=valor))
        columnas.append({"estado": valor, "label": etiqueta, "total": len(piezas), "piezas": piezas})
    return {"columnas": columnas, "estados": PiezaContenido.Estado.choices}


def _calendario_ctx(primero) -> dict:
    fin = crud.mes_siguiente(primero)
    por_dia: dict = {}
    for p in PiezaContenido.objects.filter(fecha__gte=primero - timedelta(days=7), fecha__lt=fin + timedelta(days=7)):
        por_dia.setdefault(p.fecha, []).append(p)
    # Las semanas del borde muestran días del mes vecino: se traen también sus piezas.
    semanas = []
    for sem in pycal.Calendar(0).monthdatescalendar(primero.year, primero.month):
        semanas.append([
            {"fecha": d, "en_mes": d.month == primero.month, "piezas": por_dia.get(d, [])} for d in sem
        ])
    return {
        "semanas": semanas, "dias_cortos": DIAS_CORTOS, "mes": crud.mes_str(primero),
        "titulo_mes": f"{MESES[primero.month - 1].capitalize()} {primero.year}",
        "anterior": crud.mes_str(crud.mes_anterior(primero)), "siguiente": crud.mes_str(fin),
        "sin_fecha": list(PiezaContenido.objects.filter(fecha__isnull=True).exclude(estado="publicado")[:50]),
        "hoy": timezone.localdate(),
    }


def _banco_ctx() -> dict:
    banco = PiezaContenido.objects.filter(semana="banco")
    columnas = [{"pilar": v, "label": l, "piezas": list(banco.filter(pilar=v))} for v, l in PiezaContenido.Pilar.choices]
    columnas.append({"pilar": "", "label": "Sin pilar", "piezas": list(banco.filter(pilar=""))})
    return {"columnas": columnas}


@staff_member_required
def contenido(request):
    vista = request.GET.get("vista")
    if vista not in dict(VISTAS):
        vista = "calendario"
    ctx = {"vista": vista, "vistas": VISTAS, "form": PiezaRapidaForm(), "marketing_gasto": views_marketing.gasto_del_mes(),
           "tabs": MARKETING_TABS, "tab_activa": "contenido"}
    if vista == "calendario":
        ctx.update(_calendario_ctx(crud.parse_mes(request.GET.get("mes"), timezone.localdate())))
    elif vista == "tablero":
        ctx.update(tablero_ctx())
    else:
        ctx.update(_banco_ctx())
    return render_panel(request, "panel/contenido.html", "contenido", **ctx)


@staff_member_required
@require_POST
def pieza_crear(request):
    form = PiezaRapidaForm(request.POST)
    if not form.is_valid():
        return redirect("panel:contenido")
    pieza = form.save()
    return redirect("panel:pieza_detalle", pk=pieza.pk)


@staff_member_required
def pieza_detalle(request, pk: int):
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    form = PiezaForm(request.POST, instance=pieza) if request.method == "POST" else PiezaForm(instance=pieza)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("panel:pieza_detalle", pk=pk)
    return views_marketing.render_ficha(request, pieza, form=form)


@staff_member_required
@require_POST
def pieza_estado(request, pk: int):
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    nuevo = request.POST.get("estado", "")
    if nuevo not in PiezaContenido.Estado.values:
        return HttpResponseBadRequest("Estado inválido")
    pieza.estado = nuevo
    pieza.save(update_fields=["estado"])
    return crud.responder_lista(request, "panel/partials/contenido_tablero.html", tablero_ctx(),
                                f"{reverse('panel:contenido')}?vista=tablero")


@staff_member_required
@require_POST
def pieza_publicada(request, pk: int):
    """Marca la pieza publicada con el link del post (la fecha queda como está)."""
    pieza = get_object_or_404(PiezaContenido, pk=pk)
    form = PublicadaForm(request.POST)
    if not form.is_valid():
        return views_marketing.render_ficha(request, pieza, publicada_form=form, status=400)
    pieza.estado = PiezaContenido.Estado.PUBLICADO
    pieza.link = form.cleaned_data["link"]
    pieza.save(update_fields=["estado", "link"])
    return redirect("panel:pieza_detalle", pk=pk)


@staff_member_required
@require_POST
def pieza_reenviar(request, pk: int):
    """Encola el envío de la pieza a Telegram ahora, sin mirar estado ni hora."""
    from apps.estudio import tasks

    pieza = get_object_or_404(PiezaContenido, pk=pk)
    try:
        tasks.reenviar_pieza.delay(pieza.pk)
    except Exception:  # Telegram sin configurar o caído: la ficha sigue sin marca de envío
        log.exception("no se pudo reenviar la pieza %s", pieza.pk)
    return redirect("panel:pieza_detalle", pk=pk)


@staff_member_required
@require_POST
def pieza_borrar(request, pk: int):
    return crud.borrar_objeto(request, PiezaContenido, pk, reverse("panel:contenido"))


@staff_member_required
def estrategia(request):
    return render_panel(request, "panel/estrategia.html", "marketing", tabs=MARKETING_TABS, tab_activa="estrategia",
                        **views_marketing.estrategia_ctx(encolado=request.GET.get("ideas") == "encolado"))
