"""Agenda semanal, tareas y compromisos (11.P3)."""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.estudio.models import Compromiso, Tarea

from . import crud
from .forms import CompromisoForm, TareaForm, TareaRapidaForm
from .views import render_panel

log = logging.getLogger(__name__)
DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def eventos_dia(dia: date) -> list:
    """Eventos de Google Calendar del día (cacheados por `apps.personal.calendar`)."""
    from apps.personal import calendar as gcal

    return gcal.events_for_day(dia)


def _eventos_semana(lunes: date) -> dict[date, list]:
    """{día: eventos}. Sin credencial o con Google caído devuelve {} sin ruido (degrada en silencio)."""
    out: dict[date, list] = {}
    try:
        for i in range(7):
            dia = lunes + timedelta(days=i)
            out[dia] = eventos_dia(dia)
    except Exception as exc:  # noqa: BLE001 - cualquier falla del calendario deja la agenda sin eventos
        log.info("Agenda sin Google Calendar: %s", exc)
        return {}
    return out


def _lunes(valor) -> date:
    hoy = timezone.localdate()
    d = crud.parse_fecha(valor, hoy)
    return d - timedelta(days=d.weekday())


def agenda_ctx(lunes: date, **extra) -> dict:
    hoy = timezone.localdate()
    tz = timezone.get_current_timezone()
    eventos = _eventos_semana(lunes)
    dias = []
    for i in range(7):
        dia = lunes + timedelta(days=i)
        items = []
        for t in Tarea.objects.filter(fecha=dia):
            items.append({"tipo": "tarea", "hora": t.hora, "obj": t})
        for c in Compromiso.objects.filter(inicio__gte=datetime.combine(dia, time.min, tz),
                                           inicio__lt=datetime.combine(dia + timedelta(days=1), time.min, tz)):
            items.append({"tipo": "compromiso", "hora": None if c.todo_el_dia else timezone.localtime(c.inicio).time(),
                          "obj": c})
        for e in eventos.get(dia, []):
            items.append({"tipo": "evento", "hora": None if e.todo_el_dia else e.fecha.time(), "obj": e})
        items.sort(key=lambda x: (x["hora"] is not None, x["hora"] or time.min))
        dias.append({"fecha": dia, "nombre": DIAS[i], "hoy": dia == hoy, "items": items})
    return {
        "lunes": lunes, "semana": lunes.isoformat(), "domingo": lunes + timedelta(days=6),
        "anterior": lunes - timedelta(days=7), "siguiente": lunes + timedelta(days=7),
        "dias": dias, "hoy": hoy, "esta_semana": hoy - timedelta(days=hoy.weekday()),
        "calendario_ok": bool(eventos),
        "sin_fecha": list(Tarea.objects.filter(fecha__isnull=True).exclude(estado="hecha")[:30]),
        "atrasadas": list(Tarea.objects.filter(fecha__lt=hoy).exclude(estado="hecha")[:30]),
        "estados": Tarea.Estado.choices,
        "form_tarea": TareaRapidaForm(), "form_compromiso": CompromisoForm(),
        **extra,
    }


def _volver(lunes: date) -> str:
    return f"{reverse('panel:agenda')}?semana={lunes.isoformat()}"


@staff_member_required
def agenda(request):
    return render_panel(request, "panel/agenda.html", "agenda", **agenda_ctx(_lunes(request.GET.get("semana"))))


def _crear(request, formulario):
    lunes = _lunes(request.POST.get("semana"))
    form = formulario(request.POST)
    if form.is_valid():
        form.save()
        return crud.responder_lista(request, "panel/partials/agenda_semana.html", agenda_ctx(lunes), _volver(lunes))
    if crud.es_htmx(request):
        return render(request, "panel/partials/agenda_semana.html", agenda_ctx(lunes, error=form.resumen_errores()))
    return render_panel(request, "panel/agenda.html", "agenda", **agenda_ctx(lunes, error=form.resumen_errores()))


@staff_member_required
@require_POST
def tarea_crear(request):
    return _crear(request, TareaRapidaForm)


@staff_member_required
@require_POST
def compromiso_crear(request):
    return _crear(request, CompromisoForm)


@staff_member_required
@require_POST
def tarea_estado(request, pk: int):
    tarea = get_object_or_404(Tarea, pk=pk)
    nuevo = request.POST.get("estado", "")
    if nuevo not in Tarea.Estado.values:
        return HttpResponseBadRequest("Estado inválido")
    tarea.estado = nuevo
    tarea.save(update_fields=["estado", "actualizada"])
    lunes = _lunes(request.POST.get("semana"))
    return crud.responder_lista(request, "panel/partials/agenda_semana.html", agenda_ctx(lunes), _volver(lunes))


@staff_member_required
def tarea_editar(request, pk: int):
    return crud.editar_simple(request, Tarea, TareaForm, pk, seccion="agenda", titulo="Editar tarea",
                              volver=reverse("panel:agenda"))


@staff_member_required
def compromiso_editar(request, pk: int):
    return crud.editar_simple(request, Compromiso, CompromisoForm, pk, seccion="agenda", titulo="Editar compromiso",
                              volver=reverse("panel:agenda"))


@staff_member_required
@require_POST
def tarea_borrar(request, pk: int):
    return crud.borrar_objeto(request, Tarea, pk, _volver(_lunes(request.POST.get("semana"))))


@staff_member_required
@require_POST
def compromiso_borrar(request, pk: int):
    return crud.borrar_objeto(request, Compromiso, pk, _volver(_lunes(request.POST.get("semana"))))
